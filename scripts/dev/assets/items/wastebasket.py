#!/usr/bin/env python3
"""Wastebasket in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the tapered bin with its foot band and the opening under the lid) + paper
  (crumpled paper balls over the rim, drawn only in the ``full`` state) + lid (std lid: the flip lid with its knob,
  hinge on the rim's back left end) + hinge_side / lid_side (the side view's drawing-less hinge pivot and lid);
- ``PROPS``: proportions per style (rim centre / radii, foot radii, lid band and dome, open angle);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open, full).

    python scripts/dev/assets/items/wastebasket.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wastebasket.py --style simple --save

Drawn three-quarter: seen from the front and a little above, the rim an ellipse. The lid lies shut on the rim at
rest (the emoji's look); open turns it up about the hinge at the rim's left end (seen side-on in both views), full
is open with paper balls heaped over the rim. Office bin: no default motion. Rig coords: y down, ground at y 0,
x 0 under the bin; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split, spline  # noqa: E402

META = dict(id="wastebasket", name="wastebasket", emoji="1F5D1 FE0F", group="objects", subgroup="office",
            tags=["wastebasket", "bin", "trash", "rubbish", "waste", "garbage", "delete", "office"], kind="object",
            template="object_hinged", size_cm={"h": 36}, drawn="three_quarter", main="bin", tier=1,
            aliases=["trash can", "waste bin", "rubbish bin", "garbage can"])

SKELETON = {"body": (None, 0, "body"), "paper": ("body", 1, None), "lid": ("body", 2, "lid"),
            "hinge_side": ("body", 2, None), "lid_side": ("hinge_side", 2, None)}

PROPS = {
    "rounded": {"y": -100, "rx": 50, "ry": 16, "fx": 40, "fy": 11, "fb": 13, "lx": 4, "lb": 9, "dh": 9,
                "kw": 13, "kh": 9, "A": 112},
    "simple": {"y": -106, "rx": 47, "ry": 13, "fx": 37, "fy": 9, "fb": 11, "lx": 3, "lb": 8, "dh": 7,
               "kw": 12, "kh": 7, "A": 112},
    "professional": {"y": -112, "rx": 44, "ry": 11, "fx": 34, "fy": 7, "fb": 8, "lx": 3, "lb": 6, "dh": 6,
                     "kw": 10, "kh": 5, "A": 112},
}


def arc(cx, cy, rx, ry, a0, a1, n):
    """Ellipse points from angle a0 to a1 (degrees, y down: 180 = left / back, 270 = top, 360 = right)."""
    return [[round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)), 2)] for i in range(n + 1)]


def pts_(pts):
    return [list(p) for p in pts]


class Geo:
    """The shared bin: rim ellipse, tapered wall, foot band, lid on a left hinge."""

    def __init__(self, P):
        self.P = P
        self.hinge = (-P["rx"] - P["lx"] + 3, P["y"])

    def wall_x(self, y):
        """The wall's right side x at height y (straight taper from the foot to the rim)."""
        P = self.P
        t = (-y - P["fy"]) / (-P["y"] - P["fy"])
        return P["fx"] + (P["rx"] - P["fx"]) * t

    def hull(self, n_top=20, n_bot=14):
        """Bin silhouette: rim back arc, right wall, foot front arc, left wall."""
        P = self.P
        return arc(0, P["y"], P["rx"], P["ry"], 180, 360, n_top) + arc(0, -P["fy"], P["fx"], P["fy"], 0, 180, n_bot)

    def foot_band(self, n=14):
        """The foot band: from the base arc up to a parallel arc fb higher (stroke-none face)."""
        P = self.P
        yb = -P["fy"] - P["fb"]
        xb = self.wall_x(yb)
        return (arc(0, -P["fy"], P["fx"], P["fy"], 0, 180, n)
                + arc(0, yb, xb, P["fy"] * xb / P["fx"], 180, 0, n))

    def lid(self, n=20):
        """The shut lid: dome top arc, right side, lower band arc (front), left side."""
        P = self.P
        rx, ry = P["rx"] + P["lx"], P["ry"] + 1
        return arc(0, P["y"] - P["lb"] * 0.3, rx, ry + P["dh"], 180, 360, n) + \
            arc(0, P["y"] + P["lb"] * 0.7, rx, ry, 0, 180, n)

    def lid_band(self, n=16):
        """The lid's front edge band (between the lid ellipse and its lower edge)."""
        P = self.P
        rx, ry = P["rx"] + P["lx"] - 1, P["ry"]
        return arc(0, P["y"] - P["lb"] * 0.3, rx, ry, 8, 172, n) + arc(0, P["y"] + P["lb"] * 0.7 - 1, rx, ry, 172,
                                                                       8, n)

    def knob(self):
        P = self.P
        top = P["y"] - P["lb"] * 0.3 - (P["ry"] + 1) * 0.15
        return -P["kw"], top - P["kh"] - P["dh"] * 0.6, 2 * P["kw"], P["kh"] + P["dh"] * 0.6 + 3

    def side_hull(self):
        """Side view: a straight-tapered wall (trapezoid)."""
        P = self.P
        return [[-P["rx"], P["y"]], [P["rx"], P["y"]], [P["fx"], 0], [-P["fx"], 0]]

    def side_lid(self):
        """Side view lid slab (shut): band + low dome."""
        P = self.P
        x0, x1 = -P["rx"] - P["lx"], P["rx"] + P["lx"]
        yb, yt = P["y"] + P["lb"] * 0.5, P["y"] - P["lb"] * 0.5
        return [[x0, yb], [x0, yt], [x0 + 10, yt - P["dh"]], [x1 - 10, yt - P["dh"]], [x1, yt], [x1, yb]]

    def paper_side(self, style):
        """Side view: the same balls, bottoms cut flat at the rim line."""
        P = self.P
        y = P["y"]
        out = []
        for i, (bx, by, br) in enumerate([(-20, y - 6, 17), (16, y - 5, 16), (-2, y - 18, 16)]):
            k = 11 if style == "simple" else 18
            ring = []
            for j in range(k):
                a = 2 * math.pi * j / k
                wob = 1.0 + (0.08 if (j + i) % 3 == 0 else -0.04 if (j + i) % 3 == 1 else 0.0)
                ring.append([round(bx + br * wob * math.cos(a), 2),
                             round(min(by + br * wob * math.sin(a), y + 1), 2)])
            out.append(ring)
        return out

    def paper(self, style):
        """Crumpled paper balls heaped in the opening, their bottoms cut by the rim's front arc (closed polys)."""
        P = self.P
        rx, ry, y = P["rx"] - 5, P["ry"] - 3, P["y"]
        balls = [(-17, y - 8, 17), (15, y - 6, 16), (0, y - 20, 16)]
        out = []
        for i, (bx, by, br) in enumerate(balls):
            ring = []
            k = 11 if style == "simple" else 18
            for j in range(k):
                a = 2 * math.pi * j / k
                wob = 1.0 + (0.08 if (j + i) % 3 == 0 else -0.04 if (j + i) % 3 == 1 else 0.0)
                px = bx + br * wob * math.cos(a)
                py = by + br * wob * math.sin(a)
                dx = max(-1.0, min(1.0, px / rx))
                front = y + ry * math.sqrt(max(0.0, 1 - dx * dx))
                ring.append([round(px, 2), round(min(py, front), 2)])
            out.append(ring)
        return out


def joints(G, P):
    return {"body": (0.0, 0.0), "paper": (0.0, P["y"]), "lid": G.hinge, "hinge_side": G.hinge,
            "lid_side": G.hinge}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def smooth_pts(pts, step=3.0):
    return [list(q) for q in even(pts, step)]


def draw_rounded(r, J, P):
    G = Geo(P)
    y, rx, ry = P["y"], P["rx"], P["ry"]
    part(r, J, "body")
    r.poly(smooth_pts(fillet(G.hull(), 6)), "$bin", smooth=True)
    band = [[G.wall_x(y + 14) - 22, y + 16], [G.wall_x(y + 14) - 4, y + 16], [G.wall_x(-P["fy"] - P["fb"]) - 4,
                                                                                -P["fy"] - P["fb"] - 2],
            [G.wall_x(-P["fy"] - P["fb"]) - 19, -P["fy"] - P["fb"] - 2]]
    r.poly(smooth_pts(fillet(band, 5), 2.5), "$bin.shade", smooth=True, stroke="none")
    r.poly(smooth_pts(fillet(G.foot_band(), 3), 2.5), "$rim", smooth=True, stroke="none")
    r.ellipse(0, y, rx - 1, ry - 1, "$rim", stroke="none")
    r.ellipse(0, y + 1, rx - 8, ry - 5, "$inside", stroke="none")
    r.poly(smooth_pts(arc(0, y + 1, rx - 9, ry - 6, 20, 160, 12) + arc(0, y + 3, rx - 16, ry - 8, 150, 30, 10),
                      2.5), "$bin.shade", smooth=True, stroke="none")
    r.draw("side")
    r.poly(smooth_pts(fillet(G.side_hull(), 8)), "$bin", smooth=True)
    r.poly(smooth_pts(fillet([[rx - 24, y + 16], [rx - 6, y + 16], [P["fx"] - 4, -P["fb"] - 2],
                              [P["fx"] - 19, -P["fb"] - 2]], 5), 2.5), "$bin.shade", smooth=True, stroke="none")
    r.rrect(-P["fx"] + 4, -P["fb"] - 3, 2 * P["fx"] - 8, P["fb"], 4, "$rim", stroke="none")
    r.draw()
    part(r, J, "paper")
    r.draw("full")
    for ball in G.paper("rounded"):
        r.poly(smooth_pts(ball, 2.5), "$paper", smooth=True)
    r.draw("full_side")
    for ball in G.paper_side("rounded"):
        r.poly(smooth_pts(ball, 2.5), "$paper", smooth=True)
    r.draw()
    part(r, J, "lid")
    r.poly(smooth_pts(fillet(G.lid(), 4), 2.5), "$bin", smooth=True)
    r.poly(smooth_pts(G.lid_band(), 2.5), "$rim", smooth=True, stroke="none")
    kx, ky, kw, kh = G.knob()
    r.rrect(kx, ky, kw, kh, min(kh, kw) / 2, "$rim")
    r.draw("side")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    r.poly(smooth_pts(fillet(G.side_lid(), [3, 3, 6, 6, 3, 3]), 2.5), "$bin", smooth=True)
    r.rrect(kx, ky, kw, kh, min(kh, kw) / 2, "$rim")
    r.draw()


def draw_simple(r, J, P):
    G = Geo(P)
    y, rx, ry = P["y"], P["rx"], P["ry"]
    part(r, J, "body")
    hull = G.hull(6, 4)
    r.poly(fillet(hull, 2, n=2), "$bin")
    dark = shade_split(hull, (G.wall_x(y + 10) - 40, -2), (G.wall_x(y + 10), y + 12), least=6)[1]
    if dark:
        r.poly(pts_(dark), "$bin.shade", stroke="none")
    r.poly(G.foot_band(4), "$rim", stroke="none")
    r.poly(arc(0, y, rx - 1, ry - 1, 0, 360, 12)[:-1], "$rim", stroke="none")
    r.poly(arc(0, y + 1, rx - 8, ry - 4, 0, 360, 10)[:-1], "$inside", stroke="none")
    r.draw("side")
    side = G.side_hull()
    r.poly(fillet(side, 2, n=2), "$bin")
    dark = shade_split(side, (P["fx"] - 34, -2), (rx, y + 12), least=6)[1]
    if dark:
        r.poly(pts_(dark), "$bin.shade", stroke="none")
    r.rect(-P["fx"] + 2, -P["fb"] - 2, 2 * P["fx"] - 4, P["fb"], "$rim", stroke="none")
    r.draw()
    part(r, J, "paper")
    r.draw("full")
    for ball in G.paper("simple"):
        r.poly(ball, "$paper")
    r.draw("full_side")
    for ball in G.paper_side("simple"):
        r.poly(ball, "$paper")
    r.draw()
    part(r, J, "lid")
    r.poly(fillet(G.lid(6), 1.5, n=2), "$bin")
    r.poly(G.lid_band(4), "$rim", stroke="none")
    kx, ky, kw, kh = G.knob()
    r.rect(kx, ky, kw, kh, "$rim", r=1.5)
    r.draw("side")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    r.poly(fillet(G.side_lid(), 1.5, n=2), "$bin")
    r.rect(kx, ky, kw, kh, "$rim", r=1.5)
    r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    y, rx, ry = P["y"], P["rx"], P["ry"]
    part(r, J, "body")
    r.poly(smooth_pts(fillet(G.hull(), 2), 2.5), "$bin", smooth=True)
    yt, yb = y + ry + 6, -P["fy"] - P["fb"] - 3
    r.poly([[G.wall_x(yt) - 13, yt], [G.wall_x(yt) - 1, yt], [G.wall_x(yb) - 1, yb], [G.wall_x(yb) - 11, yb]],
           "$bin.shade", stroke="none")
    for x0 in (-0.55, -0.18, 0.18):
        r.poly([[G.wall_x(yt) * x0 - 1.2, yt + 2], [G.wall_x(yt) * x0 + 1.2, yt + 2],
                [G.wall_x(yb) * x0 + 1.2, yb - 2], [G.wall_x(yb) * x0 - 1.2, yb - 2]], "$bin.shade",
               stroke="none")
    r.poly([[-G.wall_x(yt) + 6, yt + 2], [-G.wall_x(yt) + 11, yt + 2], [-G.wall_x(yb) + 13, yb - 18],
            [-G.wall_x(yb) + 9, yb - 18]], "$bin.light", stroke="none")
    r.poly(smooth_pts(G.foot_band(), 2), "$rim", smooth=True)
    r.ellipse(0, y, rx - 1, ry - 1, "$rim")
    r.ellipse(0, y + 1, rx - 6, ry - 3.5, "$inside")
    r.draw("side")
    r.poly(fillet(G.side_hull(), 2, n=3), "$bin")
    r.poly([[rx - 14, y + 4], [rx - 1, y + 4], [P["fx"] - 1, -P["fb"] - 1], [P["fx"] - 12, -P["fb"] - 1]],
           "$bin.shade", stroke="none")
    r.poly([[-rx + 7, y + 6], [-rx + 12, y + 6], [-P["fx"] + 14, -P["fb"] - 18], [-P["fx"] + 9, -P["fb"] - 18]],
           "$bin.light", stroke="none")
    r.rect(-P["fx"] + 1, -P["fb"], 2 * P["fx"] - 2, P["fb"], "$rim", r=1)
    r.draw()
    part(r, J, "paper")
    r.draw("full")
    for ball in G.paper("professional"):
        r.poly(smooth_pts(ball, 2), "$paper", smooth=True)
    r.draw("full_side")
    for ball in G.paper_side("professional"):
        r.poly(smooth_pts(ball, 2), "$paper", smooth=True)
    r.draw()
    part(r, J, "lid")
    r.poly(smooth_pts(fillet(G.lid(), 2), 2), "$bin", smooth=True)
    r.poly(smooth_pts(G.lid_band(), 2), "$rim", smooth=True, stroke="none")
    gl = arc(-rx * 0.3, y - P["lb"] * 0.3 - ry * 0.5, rx * 0.4, ry * 0.3, 200, 255, 6)
    r.poly(gl + [[gl[-1][0], gl[-1][1] + 2.5], [gl[0][0] + 3, gl[0][1] + 1.5]], "$bin.light", stroke="none")
    kx, ky, kw, kh = G.knob()
    r.rect(kx, ky, kw, kh, "$rim", r=2)
    r.draw("side")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    r.poly(fillet(G.side_lid(), 1.5, n=2), "$bin")
    r.rect(kx, ky, kw, kh, "$rim", r=2)
    r.draw()


COLOURS = {
    "rounded": {"bin": "#a9b4c2", "rim": "#76818f", "inside": "#4a4f5a", "paper": "#fffaf0", "line": "#2a323d"},
    "simple": {"bin": "#a3adb9", "rim": "#6f7988", "inside": "#4a4f5a", "paper": "#ffffff", "line": "#4a5361"},
    "professional": {"bin": "#b6bdc6", "rim": "#808894", "inside": "#565c66", "paper": "#f8f9fb",
                     "line": "#3b424c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft grey toy bin with a fat domed lid and knob, soft shade band on the right",
        "simple": "a crisp cut-card grey bin, faceted rim and lid, straight-chord shade",
        "professional": "a clean brushed-metal office bin at real ratios, pressed ribs, thin line, shade and gloss"}


def build(style: str) -> Rig:
    """One style of the wastebasket: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Wastebasket", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "lid": {"swap": "side"}, "lid_side": {"swap": "side"}})
    # the lid is drawn shut (rest = the emoji's look); open / full turn it up about the hinge (anticlockwise);
    # the side view turns the drawing-less hinge_side pivot (lid_side hangs off it; the lid's side drawing is
    # empty)
    for view in ("", "@side"):
        sw = {"swap": "side"} if view else {}
        for st, a, paper in (("closed", 0, "plain"), ("open", -P["A"], "plain"), ("full", -P["A"], "full")):
            r.state(st + view, {"lid": {"rotate": 0 if view else a, **sw},
                                "lid_side": {"swap": "side" if view else "plain"},
                                "hinge_side": {"rotate": a if view else 0},
                                "paper": {"swap": paper + "_side" if view and paper == "full" else paper}})
    r.data["description"] = (f"{style.capitalize()} wastebasket, three-quarter view from the front, a little from "
                             f"above: {LOOK[style]}; side view; states closed (lid shut, the rest look), open (lid "
                             "flipped up about its back hinge) and full (open, crumpled paper heaped over the rim). "
                             "Office bin: no default motion; play the states (closed -> open) to show it opening.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "wastebasket"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wastebasket-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
