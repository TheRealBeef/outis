#!/usr/bin/env python3
""""beach with umbrella" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the sand dune, its flat bottom on y 0) + sea (behind the sand: the water band with the
  horizon on top and a foam line where it meets the sand) + towel (a striped towel lying on the sand) + prop (the
  beach umbrella's pole, pivot where it is planted) + canopy (the striped dome, pivot on the pole under the dome:
  the closed state folds it round the pole) + spot (drawing-less, the towel's top: where a character lies or
  stands), the same in every style;
- ``PROPS``: proportions per style (dune line, sea, umbrella lean, pole, dome, gores, towel);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (open, closed).

    python scripts/dev/assets/items/beach_with_umbrella.py                     # every style: check sheets
    python scripts/dev/assets/items/beach_with_umbrella.py --style simple --save

Scenery, not a prop: a backdrop / far-plane piece (stage scale, size_cm h 400), so the items row sets shadow none
(it is the ground) and motion none (no rocking); the natural state is the umbrella folding (closed: the canopy
narrows to edge-on about the pole, then the furled cone, pre-stretched by 1 / k and mirrored, takes over).
Rig coords: y down, ground at y 0; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, convex, even, shade_split, soft, spline  # noqa: E402

META = dict(id="beach_with_umbrella", name="beach with umbrella", emoji="1F3D6 FE0F", group="travel_places",
            subgroup="place-geographic", tier=1, kind="place", template="object_rigid", drawn="side", main="sand",
            tags=["beach", "beach umbrella", "parasol", "sand", "sea", "seaside", "coast", "shore", "holiday",
                  "vacation", "summer", "towel", "scenery", "backdrop"],
            aliases=["beach", "seaside", "beach scene", "beach umbrella"])
REAL_H = 400.0

SKELETON = {"body": (None, 0, "body"), "sea": ("body", -2, None), "towel": ("body", 1, None),
            "prop": ("body", 2, "prop"), "canopy": ("prop", 3, None), "spot": ("body", 4, None)}

PROPS = {
    "rounded": {"W": 124, "dune": [(-124, -6), (-96, -34), (-50, -50), (-4, -56), (54, -52), (98, -36),
                                   (124, -6)], "sea": (-88, -6), "base": 34, "sink": 6, "lean": -13, "L": 132, "R": 70, "D": 40, "lobes": 4,
                "sc": 9, "pw": 8, "fin": 7, "towel": (-96, -34, -13, 16, 10), "fw": 11, "k": 0.18},
    "simple": {"W": 126, "dune": [(-126, -6), (-98, -34), (-52, -49), (-6, -55), (52, -51), (100, -35),
                                  (126, -6)], "sea": (-90, -6), "base": 36, "sink": 6, "lean": -12, "L": 136, "R": 72, "D": 34, "lobes": 5,
               "sc": 8, "pw": 6, "fin": 7, "towel": (-98, -36, -13, 14, 10), "fw": 10, "k": 0.16},
    "professional": {"W": 130, "dune": [(-130, -5), (-100, -30), (-54, -44), (-8, -50), (50, -47),
                                        (102, -31), (130, -5)], "sea": (-92, -5), "base": 38, "sink": 5, "lean": -11, "L": 140, "R": 74, "D": 28, "lobes": 6,
                     "sc": 6, "pw": 4, "fin": 6, "towel": (-100, -38, -12, 12, 11), "fw": 8, "k": 0.12},
}


def top_line(P, per=8):
    """The sand's top edge, left to right (a smooth curve through the dune points)."""
    return [tuple(p) for p in spline(P["dune"], per=per, closed=False)]


def top_y(P, x):
    pts = top_line(P)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / ((x1 - x0) or 1)
    return pts[-1][1]


def base(P):
    return (P["base"], top_y(P, P["base"]) + P["sink"])


def rot(P, pts):
    """Umbrella local coords (pole base at 0, 0, up = -y) -> rig px: leaned about the base, moved onto it."""
    bx, by = base(P)
    t = math.radians(P["lean"])
    c, s = math.cos(t), math.sin(t)
    return [[round(bx + x * c - y * s, 2), round(by + x * s + y * c, 2)] for x, y in pts]


def joints(P):
    bx, by = base(P)
    jc = rot(P, [(0, -P["L"] + P["D"])])[0]
    x0, x1, yb, h, sk = P["towel"]
    cx = (x0 + x1 + sk) / 2
    return {"body": (0.0, -20.0), "sea": (0.0, P["sea"][0]), "towel": (cx, yb),
            "prop": (bx, by), "canopy": tuple(jc), "spot": (cx, yb - h / 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def dome(P, s, th=90.0):
    """A point on the canopy seen from the side: s = 0 apex .. 1 rim along a meridian; th = round angle
    (0 = right, 90 = towards the viewer)."""
    rho = P["R"] * math.sin(s * math.pi / 2)
    y = -P["L"] + P["D"] * (1 - math.cos(s * math.pi / 2))
    return (rho * math.cos(math.radians(th)), y)


def tips(P):
    n = P["lobes"]
    return [180.0 - 180.0 * i / n for i in range(n + 1)]


def canopy_pts(P, meridian=12, lobe=8, flat=False):
    """The canopy silhouette: left meridian up to the apex, down the right one, then the scalloped rim back."""
    pts = [dome(P, 1 - i / meridian, 180) for i in range(meridian)]
    pts += [dome(P, i / meridian, 0) for i in range(meridian + 1)]
    ang = tips(P)[::-1]
    for a0, a1 in zip(ang, ang[1:]):
        for j in range(1, lobe + 1):
            f = j / lobe
            x, y = dome(P, 1, a0 + (a1 - a0) * f)
            rise = P["sc"] * ((1 - abs(2 * f - 1)) if flat else math.sin(math.pi * f))
            pts.append((x, y - rise))
    return pts[:-1]


def gore(P, a0, a1, n=8, lobe=8, flat=False):
    """One canopy panel between the meridians at round angles a0 > a1 (left to right), with its rim lobe."""
    pts = [dome(P, i / n, a0) for i in range(n + 1)]
    for j in range(1, lobe):
        f = j / lobe
        x, y = dome(P, 1, a0 + (a1 - a0) * f)
        rise = P["sc"] * ((1 - abs(2 * f - 1)) if flat else math.sin(math.pi * f))
        pts.append((x, y - rise))
    pts += [dome(P, 1 - i / n, a1) for i in range(n + 1)]
    return pts


def furled(P, facet=False):
    """The closed canopy (a slim cone hanging from the apex down the pole) as drawn, local coords."""
    L, fw = P["L"], P["fw"]
    prof = [(0.0, 0.0), (0.3, 0.85), (0.55, 1.0), (0.85, 0.7), (1.0, 0.45)] if facet else \
        [(0.0, 0.0), (0.18, 0.55), (0.42, 1.0), (0.7, 0.92), (0.9, 0.62), (1.0, 0.42)]
    right = [(fw * w, -L + L * 0.62 * s) for s, w in prof]
    return right[1:] + [(-x, y) for x, y in right[::-1]][:-1] + [(0.0, -L)]


def folded(P, J, pts):
    """A furled drawing pre-stretched about the canopy joint for the closed state's scale_x -k (rig px)."""
    jx = J["canopy"][0]
    return [[round(jx - (x - jx) / P["k"], 2), round(y, 2)] for x, y in pts]


def inset(pts, f=0.92):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [[round(cx + (x - cx) * f, 2), round(cy + (y - cy) * f, 2)] for x, y in pts]


def sand_hull(P):
    W = P["W"]
    return [(W, 0.0), (-W, 0.0)] + top_line(P)


def towel_pts(P):
    """The towel lying on the sand's face, seen a little from above: a flat parallelogram."""
    x0, x1, yb, h, sk = P["towel"]
    return [(x0, yb), (x1, yb), (x1 + sk, yb - h), (x0 + sk, yb - h)]


def towel_stripe(P, f0, f1):
    a, b, c, d = towel_pts(P)
    lerp = (lambda p, q, f: (p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f))
    return [lerp(a, b, f0), lerp(a, b, f1), lerp(d, c, f1), lerp(d, c, f0)]


def sea_pts(P):
    """The sea behind the dune: a flat horizon whose ends run down behind the dune's ends (corner points)."""
    W = P["W"]
    top, bot = P["sea"]
    return [(-W + 26, bot - 4), (-W + 12, top + 22), (-W + 30, top), (W - 30, top), (W - 12, top + 22), (W - 26, bot - 4)]


def foam_pts(P, wave=4, n=9, zig=False):
    """The foam line on the sea just above the sand (a wavy strip, left to right)."""
    W = P["W"] - 40
    xs = [-W + 2 * W * i / (n * 2) for i in range(n * 2 + 1)]
    up = []
    for i, x in enumerate(xs):
        yy = top_y(P, max(-P["W"], min(P["W"], x))) - 3
        if zig:
            up.append((x, yy - (wave if i % 2 else 0)))
        else:
            up.append((x, yy - wave * (0.5 + 0.5 * math.sin(i * math.pi / 2))))
    low = [(x, top_y(P, max(-P["W"], min(P["W"], x))) + 4) for x in xs[::-1]]
    return up + low


def draw_rounded(r, J, P):
    part(r, J, "body")
    hull = soft(sand_hull(P), [4, 4] + [0] * (len(sand_hull(P)) - 2), count=60)
    r.poly(hull, "$sand", smooth=True)
    _, dark = shade_split(hull, (-10, -2), (P["W"] + 10, -46), least=6)
    if dark:
        r.poly(inset(dark, 0.9), "$sand.shade", smooth=True, stroke="none")
    part(r, J, "sea")
    r.poly(soft(sea_pts(P), [0, 14, 18, 18, 14, 0], count=44), "$sea", smooth=True)
    r.poly(even(foam_pts(P, 5), 4), "$foam", smooth=True, stroke="none")
    part(r, J, "towel")
    r.poly(soft(towel_pts(P), 3, count=24), "$towel", smooth=True)
    r.poly(towel_stripe(P, 0.3, 0.5), "$stripe", stroke="none")
    r.poly(towel_stripe(P, 0.7, 0.88), "$stripe", stroke="none")
    part(r, J, "prop")
    L, pw = P["L"], P["pw"]
    r.capsule(rot(P, [(0, 0)])[0], rot(P, [(0, -L + 4)])[0], pw / 2, fill="$pole")
    r.circle(*rot(P, [(0, -L - P["fin"] * 0.6)])[0], P["fin"] * 0.75, "$pole")
    part(r, J, "canopy")
    o = canopy_pts(P, 14, 10)
    r.poly(rot(P, o), "$canopy", smooth=True)
    ang = tips(P)
    for i in (1, 3):
        g = clip(rot(P, o), convex(rot(P, gore(P, ang[i] + 3, ang[i + 1] - 3, lobe=10))))
        if g:
            r.poly(inset(g, 0.97), "$stripe", stroke="none")
    sh = rot(P, [(P["R"] * 0.25, -L + P["D"] + 2), (P["R"] * 1.05, -L + P["D"] * 0.35), (P["R"] * 1.05, -L + P["D"] + 4)])
    d = clip(rot(P, o), sh)
    if d:
        r.poly(inset(d, 0.9), "$canopy.shade", smooth=True, stroke="none")
    r.draw("furled")
    f = folded(P, J, rot(P, furled(P)))
    r.poly(f, "$canopy", smooth=True)
    r.draw()
    part(r, J, "spot")


def draw_simple(r, J, P):
    part(r, J, "body")
    hull = sand_hull(P)
    W = P["W"]
    dune = [(W, 0.0), (-W, 0.0)] + [tuple(p) for p in P["dune"]]
    r.poly(dune, "$sand")
    _, dark = shade_split(dune, (-20, 0), (W + 10, -44), least=6)
    if dark:
        r.poly(dark, "$sand.shade", stroke="none")
    del hull
    part(r, J, "sea")
    sea = sea_pts(P)
    r.poly(sea, "$sea")
    r.poly(foam_pts(P, 5, 7, zig=True), "$foam", stroke="none")
    part(r, J, "towel")
    r.poly(towel_pts(P), "$towel")
    r.poly(towel_stripe(P, 0.3, 0.5), "$stripe", stroke="none")
    r.poly(towel_stripe(P, 0.7, 0.88), "$stripe", stroke="none")
    part(r, J, "prop")
    L, pw = P["L"], P["pw"]
    r.poly(rot(P, [(-pw / 2, 0), (pw / 2, 0), (pw / 2, -L + 4), (-pw / 2, -L + 4)]), "$pole")
    f = P["fin"]
    r.poly(rot(P, [(-3, -L + 2), (3, -L + 2), (2, -L - f), (-2, -L - f)]), "$pole")
    part(r, J, "canopy")
    o = canopy_pts(P, 3, 2, flat=True)
    r.poly(rot(P, o), "$canopy")
    ang = tips(P)
    for i in (1, 3):
        g = clip(rot(P, o), convex(rot(P, gore(P, ang[i], ang[i + 1], n=3, lobe=2, flat=True))))
        if g:
            r.poly(g, "$stripe", stroke="none")
    _, dark = shade_split(rot(P, o), rot(P, [(P["R"] * 0.1, -L + P["D"] + 8)])[0],
                          rot(P, [(P["R"] * 1.1, -L + P["D"] * 0.2)])[0], least=6)
    if dark:
        r.poly(dark, "$canopy.shade", stroke="none")
    r.draw("furled")
    r.poly(folded(P, J, rot(P, furled(P, facet=True))), "$canopy")
    r.draw()
    part(r, J, "spot")


def draw_professional(r, J, P):
    part(r, J, "body")
    hull = sand_hull(P)
    r.poly(hull, "$sand")
    _, dark = shade_split(hull, (-30, 0), (P["W"] + 10, -36), least=4)
    if dark:
        r.poly(dark, "$sand.shade", stroke="none")
    part(r, J, "sea")
    sea = soft(sea_pts(P), [0, 10, 14, 14, 10, 0], count=60)
    r.poly(sea, "$sea")
    top = P["sea"][0]
    far = clip(sea, [(-P["W"], top - 4), (P["W"], top - 4), (P["W"], top + 10), (-P["W"], top + 10)])
    if far:
        r.poly(far, "$sea.shade", stroke="none")
    for x0, y0, w in ((-84, -70, 26), (-28, -74, 20), (66, -72, 24)):
        r.poly([(x0, y0), (x0 + w, y0), (x0 + w - 3, y0 + 3.8), (x0 + 3, y0 + 3.8)], "$foam", stroke="none")
    r.poly(even(foam_pts(P, 4, 11), 3), "$foam", smooth=True, stroke="none")
    part(r, J, "towel")
    r.poly(towel_pts(P), "$towel")
    r.poly(towel_stripe(P, 0.3, 0.42), "$stripe", stroke="none")
    r.poly(towel_stripe(P, 0.58, 0.7), "$stripe", stroke="none")
    part(r, J, "prop")
    L, pw = P["L"], P["pw"]
    r.poly(rot(P, [(-pw / 2, 0), (pw / 2, 0), (pw / 2, -L + 4), (-pw / 2, -L + 4)]), "$pole")
    f = P["fin"]
    r.poly(rot(P, [(-2.4, -L + 2), (2.4, -L + 2), (1.4, -L - f), (-1.4, -L - f)]), "$pole")
    part(r, J, "canopy")
    o = canopy_pts(P, 14, 8)
    ro = rot(P, o)
    r.poly(ro, "$canopy")
    ang = tips(P)
    for i in (1, 3, 5):
        g = clip(ro, convex(rot(P, gore(P, ang[i], ang[i + 1]))))
        if g:
            r.poly(g, "$stripe", stroke="none")
    g = clip(ro, convex(rot(P, gore(P, ang[4], ang[5]))))
    if g:
        r.poly(g, "$canopy.shade", stroke="none")
    g = clip(ro, convex(rot(P, gore(P, ang[5], ang[6]))))
    if g:
        r.poly(g, "$stripe.shade", stroke="none")
    gl = [dome(P, 0.3, 150), dome(P, 0.68, 150), dome(P, 0.66, 140), dome(P, 0.32, 142)]
    r.poly(rot(P, gl), "$canopy.light", smooth=True, stroke="none")
    r.draw("furled")
    fp = folded(P, J, rot(P, furled(P)))
    r.poly(fp, "$canopy", smooth=True)
    r.draw()
    part(r, J, "spot")


COLOURS = {
    "rounded": {"sand": "#f5c451", "sea": "#2fa4f0", "foam": "#ffffff", "canopy": "#e8443a", "stripe": "#fff3dc",
                "pole": "#fff3dc", "towel": "#3d8bff", "line": "#5a3a10"},
    "simple": {"sand": "#f0c060", "sea": "#3d8bff", "foam": "#ffffff", "canopy": "#e8443a", "stripe": "#fff3dc",
               "pole": "#b8c4d2", "towel": "#9b6bff", "line": "#8f6a24"},
    "professional": {"sand": "#e2c07e", "sea": "#3a8cc4", "foam": "#f4f8fb", "canopy": "#c94a3f",
                     "stripe": "#f8efdc", "pole": "#c4cad1", "towel": "#2c4c7c", "line": "#5a4a2c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy beach: one soft dune, a soft sea band, a big lobed red dome with white gores",
        "simple": "a cut-card beach: faceted dune and dome, straight sea band, one straight-chord shade each",
        "professional": "clean clipart: real-ratio dune, far-water band and glints, red / white gores, gloss"}


def build(style: str) -> Rig:
    """One style of the beach: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Beach with umbrella", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    k = P["k"]
    r.state("open", {"canopy": {"swap": "plain", "scale_x": 1}})
    r.state("closed", {"canopy": {"swap": "furled", "scale_x": -k}})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    s = REAL_H / (y1 - y0)
    r.asset(size_cm={"h": REAL_H, "w": round((x1 - x0) * s, 1)})
    r.data["description"] = (
        f"{style.capitalize()} beach scene, side view: {LOOK[style]}; golden sand dune with a towel, blue sea "
        "behind with a foam line, a red and white striped beach umbrella planted in the sand. Scenery (stage "
        "scale, a backdrop or far-plane piece): no ground shadow, no default motion; states open (rest) and "
        "closed (the canopy folds round the pole). Drawing-less part spot = the towel's top, where a character "
        "lies or stands (attach part spot).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "beach_with_umbrella"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"beach_with_umbrella-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
