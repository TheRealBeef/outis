#!/usr/bin/env python3
""""leopard" in every style (rounded, simple, professional) from one shared structure (Making assets prompt),
on the big-cat quadruped skeleton of tiger.py (paw plan: lion / tiger / leopard / wolf share these bones, so
the paw gaits retarget). The tiger builder's construction helpers (body, head, legs, front view) draw the
shared big-cat masses; this builder sets the leopard's own proportions (a lower, slimmer body, a smaller
head, a longer low tail curling up at the tip), its golden coat and its markings: rosettes on the body
(rounded round dots, simple cut-card faceted spots, professional broken rings round a darker centre), small
spots on the head and legs, spots then dark rings on the tail and a dark tip.

- ``SKELETON``: tiger.SKELETON (part ids, parents, std names, depth), the same in every style;
- ``PROPS``: proportions per style; tiger.joints(P) places the joints from them;
- ``draw_<style>(r, J, P)``: that style's shapes (side, front, blink drawings);
- ``build(style)``: skeleton + drawing + metadata + views.

    python scripts/dev/assets/items/leopard.py                        # check sheets, every style (no save)
    python scripts/dev/assets/items/leopard.py --style simple --save  # check, save when the self-check is clear

Side view facing right, ground y 0; _r near (z > 0), _l far.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig  # noqa: E402

import tiger as T  # noqa: E402

META = dict(id="leopard", name="leopard", emoji="1F406", group="animals_nature", subgroup="animal-mammal",
            tags=["leopard", "big cat", "animal", "mammal", "wild", "savanna", "jungle", "spots", "rosettes"],
            kind="creature", template="quadruped", size_cm={"h": 75, "w": 165, "d": 45}, plan="paw", drawn="side",
            main="fur", tier=2)

SKELETON = T.SKELETON
RIG_PATH_MAX = 7500
PROPS = {
    "simple": {"bl": 98, "bh": 30, "leg": 28, "head": 40, "ear": 8, "tail": 78, "lw": 13, "far": 5},
    "professional": {"bl": 104, "bh": 28, "leg": 37, "head": 31, "ear": 7, "tail": 92, "lw": 11, "far": 5},
}
FRONT = {
    "simple": {"fore": (0.11, 0.14, 0.95), "hind": (0.18, 0.205, 0.85), "chest": 0.22, "rump": 0.23, "low": 0.97,
               "bib": "bib", "tail": "curl", "shade": False},
    "professional": {"fore": (0.07, 0.075, 0.95), "hind": (0.1, 0.11, 0.85), "chest": 0.17, "rump": 0.18,
                     "low": 0.6, "leg_top": 0.72, "bib": "oval", "tail": "curl", "shade": True},
}


def into(r, pid, name=None):
    """Draw on more on an already-made part (its main drawing, or the named one)."""
    r._cur = next(p for p in r.data["parts"] if p["id"] == pid)
    r._into = None
    return r.draw(name)


def _inside(poly, x, y, margin):
    """(x, y) inside poly and at least margin from every edge."""
    n, hit = len(poly), False
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
        dx, dy = x1 - x0, y1 - y0
        t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / ((dx * dx + dy * dy) or 1.0)))
        if math.hypot(x - x0 - t * dx, y - y0 - t * dy) < margin:
            return False
    return hit


def scatter(poly, step, margin, y_max=None, x_min=None, x_max=None, seed=0):
    """Spot centres on a staggered grid inside poly (a coat pattern, not a random sprinkle): rows step apart,
    every other row shifted half a step, a small fixed wobble so it does not read as a lattice."""
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    out, row = [], 0
    y = min(ys) + margin
    while y < max(ys):
        x = min(xs) + margin + (step * 0.5 if row % 2 else 0.0)
        k = 0
        while x < max(xs):
            w = math.sin((row * 7 + k * 3 + seed) * 1.7)
            px, py = x + w * step * 0.12, y + math.cos((row * 5 + k + seed) * 2.3) * step * 0.1
            ok = (y_max is None or py <= y_max) and (x_min is None or px >= x_min) and (x_max is None or px <= x_max)
            if ok and _inside(poly, px, py, margin):
                out.append((round(px, 2), round(py, 2)))
            x += step
            k += 1
        y += step * 0.82
        row += 1
    return out


def main_poly(r, pid, name=None):
    p = next(p for p in r.data["parts"] if p["id"] == pid)
    shapes = (p.get("swaps") or {}).get(name, {}).get("shapes") if name else p.get("shapes")
    return next(sh["points"] for sh in shapes if sh.get("points"))


def _ell(x, y, rx, ry, n=10):
    return [[x + rx * math.cos(2 * math.pi * k / n), y + ry * math.sin(2 * math.pi * k / n)] for k in range(n)]


def rosette(kind, x, y, s):
    """One coat mark of size s at (x, y) as (fill, points) pieces: "dot" (rounded: a round dot), "cut" (simple: a
    crisp faceted spot), "ring" (professional: a broken ring of three dark arcs round a darker golden centre)."""
    if kind == "dot":
        return [("$spot", _ell(x, y, s, s * 0.85))]
    if kind == "cut":
        return [("$spot", [[x + s * math.cos(a) * (1.0 if i % 2 else 0.86), y + s * 0.85 * math.sin(a)]
                           for i, a in enumerate(math.radians(15 + 60 * j) for j in range(6))])]
    out = [("$fur.shade", _ell(x, y, s * 0.62, s * 0.52))]
    for a0 in (200, 320, 80):
        band = []
        for k, rr in ((1, 1.2), (-1, 0.8)):
            for a in (range(a0, a0 + 91, 18) if k > 0 else range(a0 + 90, a0 - 1, -18)):
                t = 1 - abs((a - a0 - 45) / 45) * 0.5
                q = 1 + (rr - 1) * t
                band.append([x + s * q * math.cos(math.radians(a)), y + s * 0.84 * q * math.sin(math.radians(a))])
        out.append(("$spot", band))
    return out


def marks(r, pieces):
    """Every mark of one drawing as ONE path per colour (a coat pattern is one shape, not dozens)."""
    by = {}
    for fill, pts in pieces:
        by.setdefault(fill, []).append(pts)
    for fill in sorted(by, key=lambda f: f != "$fur.shade"):
        subs = ["M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z" for pts in by[fill]]
        d = ""
        for sub in subs:
            if d and len(d) + len(sub) + 1 > RIG_PATH_MAX:
                r.path(d, fill, stroke="none")
                d = ""
            d = f"{d} {sub}".strip()
        if d:
            r.path(d, fill, stroke="none")
    return r


def coat(r, pid, kind, step, size, margin, name=None, **kw):
    into(r, pid, name)
    marks(r, [pc for x, y in scatter(main_poly(r, pid, name), step, margin, **kw) for pc in rosette(kind, x, y, size)])
    r.draw()


def leopard_face(kind, gloss=False, ruff=False, s=1.0):
    """Head markings (stroke none, inside the head): a few small solid spots on the forehead and the cheek behind
    the eye, whisker-spot dots on the muzzle; ruff = pale cheek ruff (side); gloss = $fur.light streak."""
    def dot(x, y, rad):
        if kind == "cut":
            return ("$spot", [[x - rad, y - rad * 0.6], [x, y - rad], [x + rad, y - rad * 0.6],
                              [x + rad, y + rad * 0.6], [x, y + rad], [x - rad, y + rad * 0.6]])
        return ("$spot", _ell(x, y, rad, rad * 0.88))

    def extra(r, view, x, y, hd):
        k = hd * 0.055 * s
        if view == "side":
            if ruff:
                r.ellipse(x - hd * 0.18, y + hd * 0.26, hd * 0.16, hd * 0.09, "$belly", rotate=-12, stroke="none")
            if gloss:
                r.ellipse(x - hd * 0.22, y - hd * 0.28, hd * 0.13, hd * 0.045, "$fur.light", rotate=-20,
                          stroke="none")
            marks(r, [dot(x + hd * dx, y + hd * dy, k) for dx, dy in (
                (0.0, -0.33), (0.2, -0.28), (-0.17, -0.2), (-0.34, -0.02), (-0.22, 0.12))])
            return
        if gloss:
            r.ellipse(x - hd * 0.3, y - hd * 0.22, hd * 0.12, hd * 0.045, "$fur.light", rotate=-20, stroke="none")
        marks(r, [dot(x + hd * dx, y + hd * dy, k) for dx, dy in (
            (0.0, -0.32), (-0.18, -0.22), (0.18, -0.22))]
              + [dot(x + sg * hd * dx, y + hd * dy, k) for sg in (-1, 1) for dx, dy in ((0.42, -0.04), (0.38, 0.1))])
    return extra


def tail(r, J, P, smooth, kind, seam_discs=False):
    """One long tail hanging low and curling up at the tip, three pieces along one smooth centre line (each
    reaching back into its parent along the same curve); spots along the first two pieces, dark rings near the
    end and a dark tip. Front view: the tail sweeps out to the side, clear of the torso."""
    bl, L, bh = P["bl"], P["leg"], P["bh"]
    wb, wt = P["lw"] * 0.9, P["lw"] * 0.3
    f = T._spline([J["tail_1"], J["tail_2"], J["tail_3"], J["_tip"]])

    def width(u):
        return wb + (wt - wb) * max(0.0, min(1.0, u / 3)) ** 0.8

    for i, pid in enumerate(T.TAIL_IDS):
        u0 = -0.25 if i == 0 else i - 0.22
        T.part(r, J, pid).poly(T.ribbon(f, u0, i + 1, width, cap=i == 2), "$fur", smooth=smooth)
        if seam_discs and i < 2:
            c = f(i + 1)
            r.circle(c[0], c[1], width(i + 1) * 0.42, "$fur", stroke="none")
        if i < 2:
            marks(r, [pc for u, side in ((i + 0.3, -0.18), (i + 0.72, 0.16))
                      for pc in rosette("dot" if kind == "ring" else kind, f(u)[0], f(u)[1] + width(u) * side,
                                        width(u) * 0.2)])
        else:
            marks(r, [("$spot", T.ribbon(f, u - 0.07, u + 0.07, lambda v: width(v) * 0.86, steps=2))
                      for u in (2.15, 2.42)])
            r.poly(T.ribbon(f, 2.68, 3, lambda u: width(u) * 0.78, steps=4, cap=True), "$spot", smooth=smooth,
                   stroke="none")
        if i == 0:
            r.draw("front")
            x1 = T.X + bl * 0.18
            g = T._spline([[x1, -L * 0.45], [x1 + bl * 0.18, -L * 0.62], [x1 + bl * 0.3, -(L + bh * 0.25)],
                           [x1 + bl * 0.25, -(L + bh * 0.75)]])

            def gw(u):
                return wb + (wt * 1.4 - wb) * u / 3
            r.poly(T.ribbon(g, 0, 3, gw, steps=12, cap=True), "$fur", smooth=smooth)
            marks(r, [("$spot", _ell(g(u)[0], g(u)[1], gw(u) * 0.2, gw(u) * 0.17)) for u in (0.6, 1.2)]
                  + [("$spot", T.ribbon(g, u - 0.1, u + 0.1, lambda v: gw(v) * 0.86, steps=2)) for u in (1.95, 2.35)])
            r.poly(T.ribbon(g, 2.68, 3, lambda u: gw(u) * 0.78, steps=4, cap=True), "$spot", smooth=smooth,
                   stroke="none")
            r.draw()
        else:
            r.draw("front").draw()


def leg_spots(r, P, kind, size):
    """Small spots down the near legs (upper leg / haunch and the lower legs), inside each piece."""
    for pid, step in (("leg_upper_r", size * 3.4), ("arm_upper_r", size * 3.2), ("leg_upper_l", size * 3.4),
                      ("arm_upper_l", size * 3.2)):
        coat(r, pid, "dot" if kind == "ring" else kind, step, size * (0.62 if kind == "ring" else 0.8),
             size * 1.5, seed=len(pid))


def draw_simple(r, J, P):
    T.body(r, J, P, smooth=False, stripes=0, front="stand")
    T.head(r, J, P, smooth=False, eye_kind="flat", drop=T.FRONT_DROP, snout="cut", snout_x=0.31,
           extra=leopard_face("cut", s=1.18))
    tail(r, J, P, smooth=False, kind="cut")
    T.legs(r, J, P, smooth=False, paw_r=0.9, shape="quad")
    L, bh = P["leg"], P["bh"]
    coat(r, "hips", "cut", 10.5, 3.3, 4.5, y_max=-(L + bh * 0.25))
    coat(r, "chest", "cut", 10.5, 3.3, 4.5, y_max=-(L + bh * 0.3), seed=3)
    leg_spots(r, P, "cut", 3.0)
    coat(r, "chest", "cut", 9.0, 2.8, 4.0, name="front", y_max=-(L + bh * 0.62), seed=5)


def draw_professional(r, J, P):
    T.body(r, J, P, smooth=True, stripes=0, torso=True, front="stand")
    T.head(r, J, P, smooth=True, eye_kind="oval", extra=leopard_face("ring", gloss=True, ruff=True, s=0.85),
           drop=T.FRONT_DROP, round_ears=True)
    tail(r, J, P, smooth=True, kind="ring", seam_discs=True)
    T.legs(r, J, P, smooth=True, paw_r=4, shape="one", taper=0.72, seam_discs=True)
    L, bh = P["leg"], P["bh"]
    coat(r, "hips", "ring", 11.5, 4.3, 5.0, y_max=-(L + bh * 0.42))
    leg_spots(r, P, "ring", 2.4)
    coat(r, "chest", "dot", 7.0, 1.6, 3.5, name="front", y_max=-(L + bh * 0.5), seed=5)


def draw_rounded() -> Rig:
    import _rounded as RD
    r = Rig("Leopard", "quadruped", line={"colour": "$line", "width": 3}, colours=COLOURS["rounded"])
    r.asset(style="rounded", **{**META, "size_cm": {"h": 75, "w": 130, "d": 45}})
    X = 6
    HIPS, CHEST, HEAD = (-17, -40, 31, 16), (11, -43, 23, 18), (30, -73, 24, 21)
    r.part("hips", [-14, -40], std="hips", z=0).ellipse(*HIPS, "$fur")
    marks(r, [("$spot", _ell(x, y, 3.2, 2.8)) for x, y in ((-38, -44), (-28, -50), (-17, -46), (-8, -51), (-30, -38),
                                                          (-19, -35))])
    r.draw("front").ellipse(X, -38, 15, 15, "$fur").draw()
    r.part("chest", [11, -43], parent="hips", std="chest", z=2).ellipse(*CHEST, "$fur")
    marks(r, [("$spot", _ell(x, y, 3.2, 2.8)) for x, y in ((1, -52), (9, -55), (4, -44))])
    r.ellipse(23, -37, 8, 10, "$belly", rotate=-15, stroke="none")
    r.draw("front").ellipse(X, -42, 16, 16, "$fur").ellipse(X, -36, 9.5, 11, "$belly", stroke="none")
    marks(r, [("$spot", _ell(X + sg * 11, -49, 2.6, 2.3)) for sg in (-1, 1)])
    r.draw()
    r.part("head", [23, -57], parent="chest", std="head", z=6).ellipse(*HEAD, "$fur")
    r.ellipse(39, -64, 10, 8.5, "$belly", stroke="none")
    r.path("M 47 -72 Q 52 -73 51 -69 Q 49 -66 47 -68 Z", "$nose", stroke="none")
    marks(r, [("$spot", _ell(x, y, 2.3, 2.0)) for x, y in ((24, -88), (31, -89), (18, -80), (12, -72), (16, -64))])
    r.draw("front").ellipse(X, -73, 24, 21, "$fur")
    for sg in (-1, 1):
        r.ellipse(X + sg * 7, -62, 10, 7.5, "$belly", stroke="none")
    r.ellipse(X, -67, 4.2, 3.3, "$nose", stroke="none")
    marks(r, [("$spot", _ell(X + dx, dy, 2.2, 1.9)) for dx, dy in ((0, -88), (-6, -85), (6, -85))]
          + [("$spot", _ell(X + sg * dx, dy, 2.2, 1.9)) for sg in (-1, 1) for dx, dy in ((19, -76), (17, -68))])
    r.draw()
    r.part("eye_r", [40, -77], parent="head", std="eye_r", z=9)
    RD.eye(r, 40, -77, 4.2, 5.6)
    r.draw("front")
    for ex in (X - 10, X + 10):
        RD.eye(r, ex, -76, 4.2, 5.6)
    r.draw("closed")
    RD.closed_eye(r, 40, -77, 4.2)
    r.draw("closed@front")
    for ex in (X - 10, X + 10):
        RD.closed_eye(r, ex, -76, 4.2)
    r.draw()
    r.part("ear_l", [14, -89], parent="head", std="ear_l", z=3).ellipse(13, -91, 7, 7, "$fur.shade")
    r.draw("front").ellipse(X + 17, -91, 7.5, 7.5, "$fur").ellipse(X + 17, -90, 3.6, 3.6, "$belly",
                                                                   stroke="none").draw()
    r.part("ear_r", [21, -91], parent="head", std="ear_r", z=8).ellipse(21, -92, 7.5, 7.5, "$fur")
    r.ellipse(21, -91, 3.6, 3.6, "$belly", stroke="none")
    r.draw("front").ellipse(X - 17, -91, 7.5, 7.5, "$fur").ellipse(X - 17, -90, 3.6, 3.6, "$belly",
                                                                   stroke="none").draw()
    # tail: three capsules hanging low behind the haunch, tapering, the tip curling up; spots, then a dark tip
    r.part("tail_1", [-42, -46], parent="hips", std="tail_1", z=-4).capsule([-42, -46], [-62, -36], 6, 5.6, "$fur")
    r.ellipse(-53, -42, 2.6, 2.3, "$spot", stroke="none")
    r.draw("front").path(f"M {X + 14} -22 Q {X + 38} -24 {X + 38} -44 Q {X + 38} -59 {X + 29} -61 "
                         f"Q {X + 22} -56 {X + 18} -46 Q {X + 16} -34 {X + 12} -32 Z", "$fur")
    marks(r, [("$spot", _ell(X + 31, -33, 2.6, 2.3)), ("$spot", _ell(X + 33, -45, 2.6, 2.3)),
              ("$spot", _ell(X + 29, -56, 3.2, 3.2))]).draw()
    r.part("tail_2", [-62, -36], parent="tail_1", std="tail_2", z=-5).capsule([-62, -36], [-80, -34], 5.6, 5, "$fur")
    r.ellipse(-71, -35, 2.5, 2.2, "$spot", stroke="none")
    r.draw("front").draw()
    r.part("tail_3", [-80, -34], parent="tail_2", std="tail_3", z=-6).capsule([-80, -34], [-87, -51], 5, 3.8,
                                                                              "$fur")
    r.circle(-86.6, -50.5, 3.1, "$spot", stroke="none")
    r.draw("front").draw()
    RD.quad_legs(r, fx=16, hx=-26, top_f=-30, top_h=-40, X=X, limb=6.6, low="$fur", paw="$fur", knee=-16,
                 thigh=(16, 13), front_sep=9, hind_sep=18)
    marks(into(r, "leg_upper_r"), [("$spot", _ell(x, y, 2.6, 2.3)) for x, y in ((-30, -30), (-22, -24))])
    marks(into(r, "arm_upper_r"), [("$spot", _ell(16, -24, 2.4, 2.1))]).draw()
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "arm_upper_r", "arm_upper_l"]
    r.data["gait"] = "walk"
    r.data["description"] = "Rounded (picture-book) leopard, side view facing right; front view; walks; blinks."
    return RD.views(r, "front", RD.QUAD_FRONT_Z)


COLOURS = {
    "rounded": {"fur": "#f0b040", "spot": "#3a2410", "belly": "#fff3dc", "nose": "#ff8fa3", "eye": "#2b2118",
                "line": "#5a3c0c"},
    "simple": {"fur": "#f7b440", "spot": "#3a2416", "belly": "#fff3dc", "inner": "#fff3dc", "nose": "#ff8fa3",
               "eye": "#2b2118", "lid": "#2b2118", "line": "#94630f"},
    "professional": {"fur": "#d9a441", "spot": "#2e2420", "belly": "#f8efdc", "inner": "#f8efdc",
                     "nose": "#b5706a", "eye": "#c9c55a", "pupil": "#262b33", "lid": "#262b33", "line": "#574018"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
DEPTH = {"simple": {"d": 60}, "professional": {"d": 55}}


def _build_body(style: str) -> Rig:
    if style == "rounded":
        return draw_rounded()
    T.ZOVR.clear()
    T.FRONT_ZOVR.clear()
    T.FRONT_JOINTS.clear()
    if style == "professional":
        T.ZOVR.update(T.PRO_Z)
    T.F.clear()
    T.F.update(FRONT[style])
    P = PROPS[style]
    J = T.joints(P)
    r = Rig("Leopard", "quadruped", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **{**META, "size_cm": {**META["size_cm"], **DEPTH[style]}})
    DRAW[style](r, J, P)
    r.data["gait"] = "walk"
    r.data["merge_outline"] = ["leg_upper_r", "leg_upper_l", "arm_upper_r", "arm_upper_l"]
    r.data["description"] = f"{style.capitalize()} leopard, side view facing right; front view; walks; blinks."
    return T.front_view(r)


def build(style: str) -> Rig:
    import _faces
    r = _faces.add(_build_body(style), style)
    if style == "simple":
        for p in r.data["parts"]:
            if p["id"] == "mouth":
                for dr in [{"shapes": p.get("shapes") or []}, *(p.get("swaps") or {}).values()]:
                    for sh in dr.get("shapes") or []:
                        if sh.get("shape") == "line":
                            sh["width"] = max(sh["width"], 2.3)
            if p["id"] == "head":
                for sh in p.get("shapes") or []:
                    if sh.get("fill") == "$nose" and sh.get("points"):
                        cx = sum(q[0] for q in sh["points"]) / len(sh["points"])
                        cy = sum(q[1] for q in sh["points"]) / len(sh["points"])
                        sh["points"] = [[round(cx + (x - cx) * 1.35 - 0.6, 2), round(cy + (y - cy) * 1.35, 2)]
                                        for x, y in sh["points"]]
    if style == "professional":
        for p in r.data["parts"]:
            if p["id"] == "eye_r":
                for dr in [{"shapes": p.get("shapes") or []}, *(p.get("swaps") or {}).values()]:
                    for sh in dr.get("shapes") or []:
                        if sh.get("fill") == "$pupil" and "rx" in sh:
                            sh["rx"] = max(sh["rx"], 1.25)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "leopard"))
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        found = list(found or []) + T.tail_taper_issues(raw)
        sheet.save(os.path.join(a.out, f"leopard-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
