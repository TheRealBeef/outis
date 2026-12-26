#!/usr/bin/env python3
"""Pizza slice in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the cheese wedge with its drips, pivot at the slice's centre) + crust (the baked rim
  sticking out of the wedge in another material: its own part), the same in every style;
- ``PROPS``: proportions per style (slice length, half angle, crust depth, drips, pepperoni);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the margherita variant (basil for pepperoni).

    python scripts/dev/assets/items/pizza.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/pizza.py --style simple --save

The slice lies tilted as a wedge, tip down at the lower left, crust up at the upper right, cheese drips
hanging from the lower edge. Rounded = soft smooth wedge + a fat round crust roll, round pepperoni, flat with
the crust's lower side shaded; simple = straight-sided wedge, a 3-facet crust band, octagon pepperoni, flat tab
drips, one straight-chord shade; professional = real-ratio thin slice, crust with a hard shade and a light top,
pepperoni with shade crescents, two basil leaves, one white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="pizza", name="pizza", emoji="1F355", group="food_drink", subgroup="food-prepared",
            tags=["pizza", "slice", "food", "pepperoni", "cheese", "italian", "lunch"], kind="food",
            template="object_rigid", drawn="side", main="cheese", tier=1)

SKELETON = {"body": (None, 0, "body"), "crust": ("body", 1, None)}

PROPS = {
    "rounded": {"L": 150, "phi": 23, "theta": -36, "c_in": 6, "c_out": 22,
                "drips": [(0.38, 15, 16), (0.66, 13, 12)],
                "pep": [(0.42, 0.0, 0.085), (0.74, -0.42, 0.08), (0.76, 0.42, 0.08)],
                "size": {"h": 17, "w": 19}},
    "simple": {"L": 152, "phi": 22, "theta": -36, "c_in": 5, "c_out": 19,
               "drips": [(0.36, 14, 15), (0.64, 12, 11)],
               "pep": [(0.42, 0.0, 0.08), (0.74, -0.42, 0.075), (0.76, 0.42, 0.075)],
               "size": {"h": 17, "w": 19}},
    "professional": {"L": 156, "phi": 20, "theta": -36, "c_in": 4, "c_out": 15,
                     "drips": [(0.34, 10, 13), (0.58, 8, 9), (0.8, 9, 7)],
                     "pep": [(0.44, 0.02, 0.07), (0.74, -0.45, 0.066), (0.78, 0.43, 0.068)],
                     "size": {"h": 17, "w": 19}},
}


class Frame:
    """Local slice frame (u along the axis from the tip, v across it, + = the lower edge) -> rig coords, the
    whole drawing shifted so its lowest point stands on y 0 and its box is centred on x 0."""

    def __init__(self, P):
        self.P = P
        t = math.radians(P["theta"])
        self.c, self.s = math.cos(t), math.sin(t)
        self.tan = math.tan(math.radians(P["phi"]))
        self.dx = self.dy = 0.0
        pts = self.outline_extent()
        self.dx = -(min(p[0] for p in pts) + max(p[0] for p in pts)) / 2
        self.dy = -max(p[1] for p in pts)

    def raw(self, u, v):
        return (u * self.c - v * self.s, u * self.s + v * self.c)

    def at(self, u, v):
        x, y = self.raw(u, v)
        return (round(x + self.dx, 2), round(y + self.dy, 2))

    def polar(self, rad, deg):
        a = math.radians(deg)
        return self.at(rad * math.cos(a), rad * math.sin(a))

    def edge(self, u, sign=1):
        return self.at(u, sign * u * self.tan)

    def outline_extent(self):
        P = self.P
        pts = [self.at(-4, 0)]
        for k in range(-10, 11):
            pts.append(self.polar(P["L"] + P["c_out"], (P["phi"] + 4) * k / 10))
        for us, w, d in P["drips"]:
            x, y = self.edge(us * P["L"])
            pts.append((x, y + d + w / 2))
        return pts


def joints(F):
    P = F.P
    return {"body": F.at(P["L"] * 0.55, 0), "crust": F.at(P["L"] + (P["c_out"] - P["c_in"]) / 2, 0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ngon(cx, cy, rad, n, rot=0.0):
    return [(round(cx + rad * math.cos(math.radians(rot + 360.0 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(rot + 360.0 * i / n)), 2)) for i in range(n)]


def cheese_outline(F, drip_pts):
    """Wedge: tip -> upper edge -> under the crust -> lower edge back to the tip, drips hanging (world down)
    from the lower edge. drip_pts(top_r, top_l, depth, width) gives the points of one drip, right to left."""
    P = F.P
    rad = P["L"] + 2  # reaches under the crust (inner edge L - c_in), never past its ends
    L = rad * math.cos(math.radians(P["phi"]))
    pts = []
    n = 8
    for i in range(1, n + 1):
        pts.append(F.edge(L * i / n, -1))
    for k in range(-2, 3):
        pts.append(F.polar(rad, P["phi"] * k / 3))
    drips = sorted(P["drips"], key=lambda d: -d[0])
    u = L
    for us, w, d in drips:
        uc = us * P["L"]
        steps = max(1, int((u - (uc + w / 2)) / 20))
        for j in range(1, steps):
            pts.append(F.edge(u - (u - (uc + w / 2)) * j / steps))
        pts.extend(drip_pts(F.edge(uc + w / 2), F.edge(uc - w / 2), d, w))
        u = uc - w / 2
    steps = max(1, int(u / 20))
    for j in range(1, steps):
        pts.append(F.edge(u - u * j / steps))
    return pts


def tip_pts(F, rad):
    """Round tip: an arc about a point rad in from the tip."""
    P = F.P
    cu = rad / math.sin(math.radians(P["phi"]))
    cx, cy = F.at(cu, 0)
    out = []
    a0 = P["theta"] + 90 + P["phi"]
    a1 = P["theta"] + 270 - P["phi"]
    for k in range(6):
        a = math.radians(a0 + (a1 - a0) * k / 5)
        out.append((round(cx + rad * math.cos(a), 2), round(cy + rad * math.sin(a), 2)))
    return out


def crust_band(F, n=12, round_ends=True):
    P = F.P
    ro, ri = P["L"] + P["c_out"], P["L"] - P["c_in"]
    ph = P["phi"] + 3
    outer = [F.polar(ro, -ph + 2 * ph * k / n) for k in range(n + 1)]
    inner = [F.polar(ri, ph - 2 * ph * k / n) for k in range(n + 1)]
    if not round_ends:
        return outer + inner
    cap_r = (ro - ri) / 2
    rm = (ro + ri) / 2

    def cap(deg, start, end):
        a = math.radians(deg)
        cu, cv = rm * math.cos(a), rm * math.sin(a)
        pts = []
        for k in range(1, 4):
            t = math.radians(start + (end - start) * k / 4)
            pts.append(F.at(cu + cap_r * math.cos(t), cv + cap_r * math.sin(t)))
        return pts
    return outer + cap(ph, ph, ph + 180) + inner + cap(-ph, 180 - ph, 360 - ph)


def draw_rounded(r, J, P, F):
    def drip(top_r, top_l, d, w):
        cx, cy = (top_r[0] + top_l[0]) / 2, max(top_r[1], top_l[1]) + d
        rad = w / 2
        return [(top_r[0], top_r[1] + d * 0.4), (cx + rad * 0.95, cy - rad * 0.2), (cx + rad * 0.5, cy + rad * 0.75),
                (cx - rad * 0.5, cy + rad * 0.75), (cx - rad * 0.95, cy - rad * 0.2), (top_l[0], top_l[1] + d * 0.4)]

    part(r, J, "body")
    pts = cheese_outline(F, drip)
    pts = pts + tip_pts(F, 7)
    r.poly(pts, "$cheese", smooth=True)
    for us, vs, rs in P["pep"]:
        u = us * P["L"]
        cx, cy = F.at(u, vs * u * F.tan)
        rad = rs * P["L"]
        r.circle(cx, cy, rad, "$pepperoni", stroke="none")
        r.poly(crescent(cx, cy, rad - 1, rad - 1, -20, 110, rad * 0.35), "$pepperoni.shade", smooth=True,
               stroke="none")
    part(r, J, "crust")
    r.poly(crust_band(F), "$crust", smooth=True)
    ro, ri = P["L"] + P["c_out"] - 3, P["L"] - P["c_in"] + 3
    ph = P["phi"] + 1
    sh = [F.polar(ro, ph * k / 6) for k in range(7)] + [F.polar(ri + (ro - ri) * 0.45, ph - ph * k / 6) for k in range(7)]
    r.poly(sh, "$crust.shade", smooth=True, stroke="none")


def draw_simple(r, J, P, F):
    def drip(top_r, top_l, d, w):
        b = max(top_r[1], top_l[1]) + d
        return [(top_r[0], top_r[1]), (top_r[0] - 1.5, b - 2.5), (top_r[0] - 3.5, b),
                (top_l[0] + 3.5, b), (top_l[0] + 1.5, b - 2.5), (top_l[0], top_l[1])]

    part(r, J, "body")
    pts = cheese_outline(F, drip)
    tip = F.at(-2, 0)
    pts = pts + [tip]
    r.poly(pts, "$cheese")
    a = F.at(P["L"] * 0.15, P["L"] * 0.15 * F.tan * 0.55)
    b = F.at(P["L"] * 1.1, P["L"] * 1.1 * F.tan * 0.3)
    lit, dark = chord_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, "$cheese.shade", stroke="none")
    for us, vs, rs in P["pep"]:
        u = us * P["L"]
        cx, cy = F.at(u, vs * u * F.tan)
        rad = rs * P["L"]
        oct_ = ngon(cx, cy, rad, 8, 22.5)
        r.poly(oct_, "$pepperoni", stroke="none")
        _, pd = chord_split(oct_, (cx - rad, cy + rad * 0.3), (cx + rad, cy - rad * 0.3), least=3)
        if pd:
            r.poly(pd, "$pepperoni.shade", stroke="none")
    part(r, J, "crust")
    ro, ri = P["L"] + P["c_out"], P["L"] - P["c_in"]
    ph = P["phi"] + 3
    band = [F.polar(ro - 4, -ph - 1), F.polar(ro, -ph / 3), F.polar(ro, ph / 3), F.polar(ro - 4, ph + 1),
            F.polar(ri, ph + 1), F.polar(ri + 2, ph / 3), F.polar(ri + 2, -ph / 3), F.polar(ri, -ph - 1)]
    r.poly(band, "$crust")
    ca, cb = F.polar(ri, ph * 0.1), F.polar(ro + 6, ph * 0.55)
    _, cd = chord_split(band, ca, cb, least=4)
    if cd:
        r.poly(cd, "$crust.shade", stroke="none")


def draw_professional(r, J, P, F):
    def drip(top_r, top_l, d, w):
        cx, cy = (top_r[0] + top_l[0]) / 2, max(top_r[1], top_l[1]) + d
        rad = w / 2
        return [(top_r[0], top_r[1] + 1), (cx + rad * 0.8, cy - rad * 0.8), (cx + rad * 0.55, cy + rad * 0.55),
                (cx - rad * 0.55, cy + rad * 0.55), (cx - rad * 0.8, cy - rad * 0.8), (top_l[0], top_l[1] + 1)]

    part(r, J, "body")
    pts = cheese_outline(F, drip) + tip_pts(F, 3)
    r.poly(pts, "$cheese", smooth=True)
    L = P["L"]
    sh = [F.at(L * k / 8, L * k / 8 * F.tan * 0.62) for k in range(1, 9)]
    sh += [F.edge(L * (8 - k) / 8 + 0.01) for k in range(0, 8)]
    r.poly(sh, "$cheese.shade", stroke="none")
    for us, vs, rs in P["pep"]:
        u = us * L
        cx, cy = F.at(u, vs * u * F.tan)
        rad = rs * L
        r.circle(cx, cy, rad, "$pepperoni")
        r.poly(crescent(cx, cy, rad - 1.2, rad - 1.2, -25, 115, rad * 0.32), "$pepperoni.shade", smooth=True,
               stroke="none")
        r.ellipse(cx - rad * 0.38, cy - rad * 0.4, rad * 0.32, rad * 0.14, "$pepperoni.light", rotate=-40,
                  stroke="none")
    for (us, vs, rot) in ((0.6, 0.2, -10), (0.86, -0.05, 40)):
        u = us * L
        cx, cy = F.at(u, vs * u * F.tan)
        leaf = [(cx - 7, cy), (cx - 2, cy - 3.6), (cx + 5, cy - 2.4), (cx + 8, cy), (cx + 4, cy + 3), (cx - 3, cy + 3)]
        a = math.radians(rot)
        leaf = [(round(cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a), 2),
                 round(cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a), 2)) for x, y in leaf]
        r.poly(leaf, "$basil", smooth=True)
    g = [F.at(L * 0.3, -L * 0.3 * F.tan * 0.62), F.at(L * 0.46, -L * 0.46 * F.tan * 0.78),
         F.at(L * 0.47, -L * 0.47 * F.tan * 0.62), F.at(L * 0.32, -L * 0.32 * F.tan * 0.45)]
    r.poly(g, "#ffffff", smooth=True, stroke="none")
    part(r, J, "crust")
    band = crust_band(F, round_ends=True)
    r.poly(band, "$crust", smooth=True)
    ro, ri = P["L"] + P["c_out"] - 1.5, P["L"] - P["c_in"] + 1.5
    ph = P["phi"] + 2
    shade = [F.polar(ro, ph * (k / 6) * 1.0 - ph * 0.15) for k in range(7)]
    shade += [F.polar(ri + (ro - ri) * 0.55, ph - (ph * 1.15) * k / 6) for k in range(7)]
    r.poly(shade, "$crust.shade", smooth=True, stroke="none")
    lt = [F.polar(ro - 3, -ph * 0.85 + ph * 0.6 * k / 5) for k in range(6)]
    lt += [F.polar(ro - 6.5, -ph * 0.25 - ph * 0.6 * k / 5) for k in range(6)]
    r.poly(lt, "$crust.light", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"cheese": "#ffd23f", "crust": "#e0953a", "pepperoni": "#e8443a", "line": "#5a3a10"},
    "simple": {"cheese": "#ffd23f", "crust": "#d9954a", "pepperoni": "#e8443a", "line": "#8c6512"},
    "professional": {"cheese": "#e2b843", "crust": "#cf9f6e", "pepperoni": "#c94a3f", "basil": "#4e9a58",
                     "line": "#5a4518"},
}
MARGHERITA = {
    "rounded": {"pepperoni": "#fff3dc"},
    "simple": {"pepperoni": "#fff3dc"},
    "professional": {"pepperoni": "#f8efdc"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft smooth wedge with a fat round crust roll and round pepperoni",
        "simple": "straight-sided wedge with a faceted crust band, octagon pepperoni and flat drips",
        "professional": "thin real-ratio slice with a baked crust, shaded pepperoni, basil and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    F = Frame(P)
    J = joints(F)
    r = Rig("Pizza", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P, F)
    r.variant("topping", "margherita", colours=MARGHERITA[style])
    r.data["description"] = (f"{style.capitalize()} pizza slice, tip down at the lower left and crust up at the "
                             f"upper right, cheese dripping from the lower edge: {LOOK[style]}; topping variant "
                             f"margherita.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "pizza"),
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
        sheet.save(os.path.join(a.out, f"pizza-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
