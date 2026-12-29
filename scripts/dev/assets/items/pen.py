#!/usr/bin/env python3
""""pen" (a click ballpoint) in every style (rounded, simple, professional) from one shared structure (the
asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the barrel + grip, on y 0), tip (metal point cone + ink ball), clip, button (push
  button); the same in every style (one piece: nothing moves; the point, clip and button stick out of the barrel in
  another material, so each is its own part);
- ``PROPS``: per style the pen's length, barrel radius, tilt and the stations along the axis;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/pen.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/pen.py --style simple --save

Side view of a pen leaning on its point (the point at the lower left on the ground, the button at the upper
right): blue barrel, darker grip band by the point, silver point cone, clip and button, dark ink ball.
Rounded = one chunky soft hull, a soft shade band down the lower side, flat; simple = straight-sided cut-card
barrel, crisp cone, one straight chord shade along the axis; professional = slim real-ratio pen, silver ring,
grip ridges, underside shade and a gloss streak along the top.

Rig coords: y down, ground at y 0, x 0 under the pen's centre; light from the top left. Pen frame: u along the
axis from the ball (u 0) to the button end (u L), v across it (v > 0 = the lower-right side).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

LENGTH_CM = 14.0
META = dict(id="pen", name="pen", emoji="1F58A FE0F", group="objects", subgroup="writing",
            tags=["pen", "ballpoint", "ballpoint pen", "biro", "writing", "write", "sign", "signature", "office",
                  "school", "stationery"],
            kind="object", template="object_rigid", drawn="side", main="barrel", tier=1,
            aliases=["ballpoint pen", "biro", "ink pen"])

SKELETON = {"body": (None, 0), "tip": ("body", -1), "button": ("body", -1), "clip": ("body", 1)}

PROPS = {
    "rounded": {"L": 215, "R": 17, "tilt": 50, "ball": 4.6, "c1": 0.13, "g1": 0.37, "b1": 0.90,
                "cone": 0.56, "grip0": 0.62, "btn": 0.56, "k0": 0.56, "k1": 0.87, "kw": 0.42, "rad": 9},
    "simple": {"L": 222, "R": 14, "tilt": 50, "ball": 4.4, "c1": 0.12, "g1": 0.36, "b1": 0.91,
               "cone": 0.55, "grip0": 0.66, "btn": 0.6, "k0": 0.55, "k1": 0.88, "kw": 0.44, "rad": 3,
               "straight": True},
    "professional": {"L": 232, "R": 9.5, "tilt": 50, "ball": 2.6, "c1": 0.10, "g1": 0.36, "b1": 0.93,
                     "cone": 0.5, "grip0": 0.78, "btn": 0.62, "k0": 0.52, "k1": 0.89, "kw": 0.36, "rad": 2},
}

COLOURS = {
    "rounded": {"barrel": "#3d8bff", "grip": "#2a63d6", "metal": "#b8c4d2", "ball": "#4a4f5a", "line": "#143468"},
    "simple": {"barrel": "#3d8bff", "grip": "#2b66d0", "metal": "#b8c4d2", "ball": "#4a4f5a", "line": "#1f4f99"},
    "professional": {"barrel": "#3a7cc4", "grip": "#2c4c7c", "metal": "#c4cad1", "ball": "#5a606b",
                     "line": "#173250"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Frame:
    """Pen frame -> rig px: the ball's centre at (0, -ball) before centring, axis tilted up to the right."""

    def __init__(self, P):
        a = math.radians(P["tilt"])
        self.c, self.s = math.cos(a), math.sin(a)
        L, R, b = P["L"], P["R"], P["ball"]
        self.ox, self.oy = 0.0, -b
        ends = [self._raw(0, 0), self._raw(L - R * P["btn"], 0)]
        xs = [ends[0][0] - b, ends[1][0] + R * P["btn"] + R * self.s]
        self.ox = -(xs[0] + xs[1]) / 2

    def _raw(self, u, v):
        return (self.ox + u * self.c + v * self.s, self.oy - u * self.s + v * self.c)

    def __call__(self, u, v):
        x, y = self._raw(u, v)
        return (round(x, 2), round(y, 2))

    def pts(self, uv):
        return [self(u, v) for u, v in uv]


def rounded_corners(pts, rad, steps=5):
    """Polygon (u, v) points with each corner cut by a quadratic arc rad px back (rad: number or per-corner list)."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        rr = rad[i] if isinstance(rad, (list, tuple)) else rad
        if not rr:
            out.append(tuple(p1))
            continue

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rr, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        for j in range(steps + 1):
            t = j / steps
            out.append(((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * p1[0] + t * t * b[0],
                        (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * p1[1] + t * t * b[1]))
    return out


def even(pts, step=5.0):
    """Resample a closed outline at even spacing (smooth polys overshoot on uneven points)."""
    pts = [tuple(p) for p in pts]
    segs = [(pts[i - 1], pts[i]) for i in range(1, len(pts))] + [(pts[-1], pts[0])]
    total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs)
    n = max(8, int(total / step))
    out, acc, k = [], 0.0, 0
    for a, b in segs:
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        while k < n and k * total / n <= acc + d:
            t = (k * total / n - acc) / d if d else 0
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            k += 1
        acc += d
    return out


def profile(P, u0, u1, grip_half0, n=8):
    """Returns the + side (u, h) list."""
    L, R = P["L"], P["R"]
    g1 = P["g1"] * L
    side = []
    for j in range(n + 1):
        t = j / n
        u = u0 + (g1 - u0) * t
        e = t if P.get("straight") else 1 - (1 - t) ** 2
        side.append((u, grip_half0 + (R - grip_half0) * e))
    side.append((u1, R))
    return side


def hull_uv(P, top_round):
    """The barrel + grip hull in (u, v): + side up the axis, the top end, - side back down."""
    L, R = P["L"], P["R"]
    u0, u1 = P["c1"] * L, P["b1"] * L
    side = profile(P, u0, u1, R * P["grip0"])
    plus = [(u, h) for u, h in side]
    minus = [(u, -h) for u, h in reversed(side)]
    pts = plus + minus
    rads = [P["rad"] * 0.6] + [0] * (len(side) - 2) + [top_round, top_round] + [0] * (len(side) - 2) + [P["rad"] * 0.6]
    return pts, rads


def grip_uv(P, inset=0.0):
    L = P["L"]
    u0, g1 = P["c1"] * L, P["g1"] * L
    side = profile(P, u0, g1, P["R"] * P["grip0"])[:-1]
    side = [(u, h - inset) for u, h in side]
    return [(u, h) for u, h in side] + [(u, -h) for u, h in reversed(side)]


def cone_uv(P, crisp):
    """Point cone from the ball to under the grip (reaches past c1 into the barrel)."""
    L, R, b = P["L"], P["R"], P["ball"]
    c1 = P["c1"] * L
    hb = R * P["cone"]
    tipw = b * 1.05
    under = c1 + R * 0.5
    if crisp:
        return [(0, tipw * 0.6), (b * 1.4, tipw), (c1, hb), (under, hb), (under, -hb), (c1, -hb), (b * 1.4, -tipw),
                (0, -tipw * 0.6)]
    nose = [(b * (1 - math.sin(math.radians(t))), tipw * math.cos(math.radians(t))) for t in range(0, 91, 30)][::-1]
    pts = list(nose)
    for j in range(1, 6):
        t = j / 5
        pts.append((b + (c1 - b) * t, tipw + (hb - tipw) * (t ** 0.8)))
    pts += [(under, hb), (under, -hb)]
    pts += [(u, -h) for u, h in reversed(pts[:-2]) if h > 1e-6]
    return pts


def parts(r, F, P, which):
    L = P["L"]
    joints = {"body": F(0.5 * L, 0), "tip": F(P["c1"] * L, 0), "button": F(P["b1"] * L, 0),
              "clip": F(P["k1"] * L, -P["R"])}
    parent, z = SKELETON[which]
    x, y = joints[which]
    return r.part(which, [x, y], parent=parent, std="body" if which == "body" else None, z=z)


def draw_rounded(r, F, P):
    L, R = P["L"], P["R"]
    parts(r, F, P, "body")
    pts, rads = hull_uv(P, R)
    r.poly(F.pts(even(rounded_corners(pts, rads))), "$barrel", smooth=True)
    r.poly(F.pts(rounded_corners(grip_uv(P), [P["rad"] * 0.6] + [0] * 16 + [P["rad"] * 0.6])), "$grip",
           stroke="none")
    band = [(P["g1"] * L + 6, R * 0.38), (P["b1"] * L - R * 0.9, R * 0.38), (P["b1"] * L - R * 0.55, R),
            (P["g1"] * L + 2, R)]
    r.poly(F.pts(rounded_corners(band, [6, 8, 0, 0])), "$barrel.shade", stroke="none")
    parts(r, F, P, "tip")
    r.poly(F.pts(even(rounded_corners(cone_uv(P, False), 2), 4)), "$metal", smooth=True)
    r.circle(*F(P["ball"] * 0.95, 0), P["ball"] * 0.72, "$ball", stroke="none")
    parts(r, F, P, "button")
    hb = R * P["btn"]
    r.capsule(F(P["b1"] * L - R * 0.6, 0), F(L - hb, 0), hb, fill="$metal")
    parts(r, F, P, "clip")
    kw = R * P["kw"]
    r.capsule(F(P["k0"] * L, -R - kw * 0.55), F(P["k1"] * L, -R - kw * 0.55), kw, fill="$metal")
    r.capsule(F(P["k1"] * L, -R - kw * 0.55), F(P["k1"] * L + R * 0.2, -R * 0.4), kw, fill="$metal")


def _chord(r, F, uv, fill, v_cut):
    """Shade the lower-right side of a (u, v) shape below the axis line v = v_cut (simple's chord)."""
    pts = F.pts(uv)
    a, b = F(-50, v_cut), F(400, v_cut)
    _lit, dark = chord_split(pts, a, b, least=3)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, F, P):
    L, R = P["L"], P["R"]
    parts(r, F, P, "body")
    pts, rads = hull_uv(P, P["rad"])
    hull = rounded_corners(pts, rads, steps=2)
    r.poly(F.pts(hull), "$barrel")
    grip = grip_uv(P)
    r.poly(F.pts(grip), "$grip", stroke="none")
    _chord(r, F, hull, "$barrel.shade", R * 0.3)
    _chord(r, F, grip, "$grip.shade", R * 0.3)
    parts(r, F, P, "tip")
    cone = cone_uv(P, True)
    r.poly(F.pts(cone), "$metal")
    _chord(r, F, cone, "$metal.shade", R * 0.1)
    b = P["ball"]
    r.poly(F.pts([(b * 0.25, b * 0.5), (b * 1.5, b * 0.8), (b * 1.5, -b * 0.8), (b * 0.25, -b * 0.5)]), "$ball",
           stroke="none")
    parts(r, F, P, "button")
    hb = R * P["btn"]
    btn = rounded_corners([(P["b1"] * L - R * 0.5, hb), (L, hb), (L, -hb), (P["b1"] * L - R * 0.5, -hb)],
                          [0, 2, 2, 0], steps=2)
    r.poly(F.pts(btn), "$metal")
    _chord(r, F, btn, "$metal.shade", hb * 0.2)
    parts(r, F, P, "clip")
    kw = R * P["kw"]
    v0, v1 = -R - kw * 1.05, -R + kw * 0.2
    clip = rounded_corners([(P["k0"] * L, v1), (P["k0"] * L, v0), (P["k1"] * L + R * 0.3, v0),
                            (P["k1"] * L + R * 0.3, -R * 0.3), (P["k1"] * L - R * 0.2, -R * 0.3),
                            (P["k1"] * L - R * 0.2, v1)], [2, 2, 2, 0, 0, 0], steps=2)
    r.poly(F.pts(clip), "$metal")


def draw_professional(r, F, P):
    L, R = P["L"], P["R"]
    parts(r, F, P, "body")
    pts, rads = hull_uv(P, R * 0.7)
    r.poly(F.pts(rounded_corners(pts, rads)), "$barrel")
    g1, b1 = P["g1"] * L, P["b1"] * L
    r.poly(F.pts(rounded_corners([(g1 + 2, R * 0.42), (b1 - R * 0.6, R * 0.42), (b1 - R * 0.2, R - 0.5),
                                  (g1 + 2, R - 0.5)], [2, 3, 0, 0])), "$barrel.shade", stroke="none")
    r.poly(F.pts(rounded_corners([(g1 + 10, -R * 0.62), (b1 - R * 1.6, -R * 0.62), (b1 - R * 1.8, -R * 0.36),
                                  (g1 + 12, -R * 0.36)], 1.5)), "$barrel.light", stroke="none")
    grip = grip_uv(P)
    r.poly(F.pts(rounded_corners(grip, [2] + [0] * 16 + [2])), "$grip")
    u0 = P["c1"] * L
    for f in (0.3, 0.5, 0.7):
        u = u0 + (g1 - u0) * f
        h = R * (0.62 + 0.3 * f)
        r.poly(F.pts([(u - 1.1, -h * 0.8), (u + 1.1, -h * 0.8), (u + 1.1, h * 0.8), (u - 1.1, h * 0.8)]),
               "$grip.shade", stroke="none")
    r.poly(F.pts([(u0 + 3, R * 0.35), (g1 - 2, R * 0.6), (g1 - 2, R - 0.6), (u0 + 3, R * P["grip0"] - 0.4)]),
           "$grip.shade", stroke="none")
    r.poly(F.pts([(g1 - 2.5, R + 0.4), (g1 + 3, R + 0.4), (g1 + 3, -R - 0.4), (g1 - 2.5, -R - 0.4)]), "$metal")
    r.poly(F.pts([(g1 - 2.5, R * 0.35), (g1 + 3, R * 0.35), (g1 + 3, R + 0.4), (g1 - 2.5, R + 0.4)]),
           "$metal.shade", stroke="none")
    parts(r, F, P, "tip")
    cone = cone_uv(P, False)
    r.poly(F.pts(cone), "$metal")
    c1 = P["c1"] * L
    r.poly(F.pts([(P["ball"] * 1.2, P["ball"] * 0.3), (c1, R * 0.12), (c1, R * P["cone"] - 0.5)]),
           "$metal.shade", stroke="none")
    r.circle(*F(P["ball"] * 0.95, 0), P["ball"] * 0.72, "$ball", stroke="none")
    parts(r, F, P, "button")
    hb = R * P["btn"]
    btn = rounded_corners([(b1 - R * 0.5, hb), (L, hb), (L, -hb), (b1 - R * 0.5, -hb)], [0, 2.5, 2.5, 0])
    r.poly(F.pts(btn), "$metal")
    r.poly(F.pts([(b1, hb * 0.3), (L - 1.2, hb * 0.3), (L - 1.2, hb - 0.4), (b1, hb - 0.4)]), "$metal.shade",
           stroke="none")
    parts(r, F, P, "clip")
    kw = R * P["kw"]
    k0, k1 = P["k0"] * L, P["k1"] * L
    v0, v1 = -R - kw * 1.15, -R + 0.6
    clip = rounded_corners([(k0 - 1, v1), (k0 - 2, v0 + 1), (k0 + 3, v0), (k1 + R * 0.5, v0),
                            (k1 + R * 0.5, -R * 0.2), (k1 - R * 0.4, -R * 0.2), (k1 - R * 0.4, v1)],
                           [1.5, 2, 2, 2, 1, 0, 0])
    r.poly(F.pts(clip), "$metal")
    r.poly(F.pts([(k0 + 5, v0 + 0.9), (k1 - 2, v0 + 0.9), (k1 - 2, v0 + 2.1), (k0 + 6, v0 + 2.1)]), "#ffffff",
           stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    F = Frame(P)
    r = Rig("Pen", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, F, P)
    L, R, a = P["L"], P["R"], math.radians(P["tilt"])
    h = L * math.sin(a) + R * math.cos(a) * 1.4 + P["ball"]
    w = L * math.cos(a) + R * math.sin(a) * 1.4 + P["ball"]
    k = LENGTH_CM / L
    meta = dict(META)
    meta["size_cm"] = {"h": round(h * k, 1), "w": round(w * k, 1), "d": round(2 * R * k * 1.2, 1)}
    r.asset(style=style, **meta)
    r.wear("hand_r", "centre", spot=F((P["c1"] + P["g1"]) / 2 * L, 0))
    look = {"rounded": "chunky soft", "simple": "crisp cut-card", "professional": "slim clean real-ratio"}[style]
    r.data["description"] = (f"{style.capitalize()} click ballpoint pen, side view, leaning on its point: {look} "
                             "blue barrel with a darker grip, silver point, clip and push button. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "pen"),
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
        sheet.save(os.path.join(a.out, f"pen-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
