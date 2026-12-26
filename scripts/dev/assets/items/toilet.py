#!/usr/bin/env python3
"""Toilet in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: pedestal, bowl, rim with the seat ring and the bowl's opening) + tank (the
  cistern on the bowl's back shelf, behind everything) + handle (std handle: the flush lever on the tank's back
  end) + lid (std lid: on the hinge at the back of the seat) + seat (drawing-less spot on the seat: attach a
  sitter there);
- ``PROPS``: proportions per style (rim centre / radii, tank box, pedestal, lid thickness, open angle);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (open, closed, flush).

    python scripts/dev/assets/items/toilet.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/toilet.py --style simple --save

Drawn three-quarter: seen from the front right and a little above, tank on the left, the bowl pointing right; the
rim shows as an ellipse (seat ring, the bowl's opening with water). The lid hinges on the back of the seat: its
drawing is made lying shut on the rim (``closed frame``) and turned up by -A about the hinge, so the rest drawing
(the emoji's look) is the lid standing open against the tank and the closed state turns it back by +A; the same
turn works in the side view (the hinge is seen side-on in both). Household furniture: no default motion.
Rig coords: y down, ground at y 0, x 0 under the bowl; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, ellipse_points, even, fillet, shade_split, spline  # noqa: E402

META = dict(id="toilet", name="toilet", emoji="1F6BD", group="objects", subgroup="household",
            tags=["toilet", "loo", "wc", "lavatory", "bathroom", "restroom", "flush", "furniture"], kind="object",
            template="object_hinged", size_cm={"h": 82}, drawn="three_quarter", main="porcelain", tier=1,
            aliases=["loo", "wc", "lavatory"])

SKELETON = {"body": (None, 0, "body"), "tank": ("body", -2, None), "handle": ("tank", -1, "handle"),
            "seat": ("body", 1, None), "lid": ("body", 2, "lid"), "hinge_side": ("body", 2, None),
            "lid_side": ("hinge_side", 2, None)}

PROPS = {
    "rounded": {"cx": 16, "y": -84, "rx": 48, "ry": 17, "tx0": -70, "tx1": -24, "tt": -150, "cap": 12,
                "pt": -42, "pf": 30, "pb": -10, "ff": 40, "fb": -22, "lt": 7, "A": 100, "lev": 15},
    "simple": {"cx": 16, "y": -86, "rx": 47, "ry": 14, "tx0": -68, "tx1": -24, "tt": -154, "cap": 10,
               "pt": -44, "pf": 27, "pb": -8, "ff": 36, "fb": -18, "lt": 6, "A": 100, "lev": 14},
    "professional": {"cx": 16, "y": -88, "rx": 46, "ry": 12, "tx0": -66, "tx1": -26, "tt": -160, "cap": 8,
                     "pt": -46, "pf": 24, "pb": -6, "ff": 33, "fb": -15, "lt": 5, "A": 100, "lev": 13},
}


def rot(pts, c, deg):
    """Points turned by ``deg`` about c (y down: positive = clockwise on screen, as the rig turns parts)."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [[round(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, 2),
             round(c[1] + (x - c[0]) * sa + (y - c[1]) * ca, 2)] for x, y in pts]


def arc(cx, cy, rx, ry, a0, a1, n):
    """Ellipse points from angle a0 to a1 (degrees, y down: 180 = back, 270 = top, 360 = front)."""
    return [[round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)), 2)] for i in range(n + 1)]


class Geo:
    """The shared toilet: rim ellipse, bowl + pedestal profile, tank box, hinge."""

    def __init__(self, P):
        self.P = P
        self.hinge = (P["cx"] - P["rx"] + 4, P["y"] - 2)

    def under(self):
        """The bowl's underside and pedestal from the rim front round to the shelf under the tank (control
        points, front to back)."""
        P = self.P
        cx, y, rx = P["cx"], P["y"], P["rx"]
        return [[cx + rx, y], [cx + rx * 0.92, y + 15], [cx + rx * 0.62, y + 31], [P["pf"] + 2, P["pt"]],
                [P["pf"] - 1, -18], [P["ff"], 0], [P["fb"], 0], [P["pb"] - 2, -18], [P["pb"], P["pt"]],
                [P["pb"] - 14, y + 30], [P["tx0"] + 10, y + 12], [P["tx0"] + 4, y + 4]]

    def side_top(self):
        """The side view's top: the seat slab's flat top from the shelf to the rim front."""
        P = self.P
        return [[P["tx0"] + 4, P["y"] - 4], [P["cx"] + P["rx"] - 4, P["y"] - 4]]

    def lid_closed(self, ry=None, lt=None):
        """The lid lying shut on the rim (the closed frame): top ellipse over a thickness band."""
        P = self.P
        ry = P["ry"] if ry is None else ry
        lt = P["lt"] if lt is None else lt
        cx, cy, rx = P["cx"] + 1, P["y"] - lt - 1, P["rx"] - 2
        top = arc(cx, cy, rx, ry, 180, 360, 18)
        low = arc(cx, cy + lt, rx, ry, 0, 180, 18)
        return top + low, (cx, cy, rx, ry, lt)

    def lid_side(self):
        """The side view's lid slab (closed frame)."""
        P = self.P
        hx, hy = self.hinge
        x1 = P["cx"] + P["rx"] - 2
        return [[hx, hy - P["lt"]], [x1, hy - P["lt"]], [x1, hy + 1], [hx, hy + 1]]

    def crease(self):
        """A shade strip along the side lid's top face (it faces the tank when open, so the lid reads on it)."""
        P = self.P
        hx, hy = self.hinge
        x1 = P["cx"] + P["rx"] - 6
        return [[hx + 3, hy - P["lt"] + 1], [x1, hy - P["lt"] + 1], [x1, hy - P["lt"] + 4], [hx + 3, hy - P["lt"] + 4]]

    def up(self, pts):
        """Closed-frame points turned up onto the open pose (the rest drawing)."""
        return rot(pts, self.hinge, -self.P["A"])


def joints(G, P):
    tx = (P["tx0"] + P["tx1"]) / 2
    return {"body": (0.0, 0.0), "tank": (tx, P["y"] + 4), "handle": (P["tx0"] + 4, P["tt"] + 14),
            "seat": (P["cx"], P["y"] - 2), "lid": G.hinge, "hinge_side": G.hinge, "lid_side": G.hinge}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def smooth_pts(pts, step=3.0):
    return [list(q) for q in even(pts, step)]


def draw_rounded(r, J, P):
    G = Geo(P)
    cx, y, rx, ry = P["cx"], P["y"], P["rx"], P["ry"]
    part(r, J, "body")
    hull = arc(cx, y, rx, ry, 180, 360, 20)[:-1] + spline(G.under(), per=6, closed=False)
    r.poly(smooth_pts(fillet(hull, 4)), "$porcelain", smooth=True)
    r.poly(smooth_pts(spline([[P["pf"] + 1, P["pt"] + 3], [P["pf"] - 1, -18], [P["ff"] - 1, -1],
                              [P["pf"] - 10, -4], [P["pf"] - 9, P["pt"] + 6]], per=5)),
           "$porcelain.shade", smooth=True, stroke="none")
    r.ellipse(cx, y, rx - 4, ry - 3, "$seat", stroke="none")
    r.ellipse(cx + 3, y + 1, rx * 0.64, ry * 0.52, "$porcelain.shade", stroke="none")
    r.ellipse(cx + 7, y + 3, rx * 0.46, ry * 0.32, "$water", stroke="none")
    r.draw("side")
    side = G.side_top() + spline(G.under()[1:], per=6, closed=False)
    r.poly(smooth_pts(fillet(side, 6)), "$porcelain", smooth=True)
    r.poly(smooth_pts(spline([[P["pf"] + 1, P["pt"] + 3], [P["pf"] - 1, -18], [P["ff"] - 1, -1],
                              [P["pf"] - 10, -4], [P["pf"] - 9, P["pt"] + 6]], per=5)),
           "$porcelain.shade", smooth=True, stroke="none")
    r.capsule([P["tx0"] + 12, y - 1], [cx + rx - 14, y - 1], 2.5, fill="$seat", stroke="none")
    r.draw()
    part(r, J, "tank")
    tw, th = P["tx1"] - P["tx0"], P["y"] + 6 - P["tt"]
    r.rrect(P["tx0"], P["tt"], tw, th, 11, "$porcelain")
    r.rrect(P["tx0"] - 4, P["tt"] - P["cap"], tw + 8, P["cap"] + 6, 6, "$porcelain")
    r.rrect(P["tx0"] + 2, P["tt"] + 2, tw - 4, 5, 2.5, "$porcelain.shade", stroke="none")
    part(r, J, "handle")
    hx, hy = J["handle"]
    r.capsule([hx, hy], [hx - P["lev"], hy + 3], 3.6, fill="$metal")
    r.circle(hx, hy, 5.5, "$metal")
    part(r, J, "seat")
    part(r, J, "lid")
    pts, (lx, ly, lrx, lry, lt) = G.lid_closed()
    r.poly(G.up(smooth_pts(pts, 2.5)), "$porcelain", smooth=True)
    band = arc(lx, ly, lrx - 1, lry - 1, 10, 170, 14) + arc(lx, ly + lt - 1, lrx - 1, lry - 1, 170, 10, 14)
    r.poly(G.up(band), "$porcelain.shade", stroke="none")
    r.draw("side")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    r.poly(G.up(smooth_pts(fillet(G.lid_side(), [2, 3, 3, 2]), 2)), "$porcelain", smooth=True)
    r.poly(G.up(G.crease()), "$porcelain.shade", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    G = Geo(P)
    cx, y, rx, ry = P["cx"], P["y"], P["rx"], P["ry"]
    part(r, J, "body")
    under = [list(p) for p in G.under()]
    hull = arc(cx, y, rx, ry, 180, 360, 6)[:-1] + under
    r.poly(fillet(hull, 2, n=2), "$porcelain")
    dark = shade_split(under[2:-2], (P["pb"] + 10, -6), (cx + rx, y + 4), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$porcelain.shade", stroke="none")
    r.poly(arc(cx, y, rx - 4, ry - 3, 0, 360, 12)[:-1], "$seat", stroke="none")
    r.poly(arc(cx + 3, y + 1, rx * 0.64, ry * 0.55, 0, 360, 10)[:-1], "$porcelain.shade", stroke="none")
    r.poly(arc(cx + 7, y + 3, rx * 0.46, ry * 0.34, 0, 360, 8)[:-1], "$water", stroke="none")
    r.draw("side")
    side = G.side_top() + under[1:]
    r.poly(fillet(side, 2, n=2), "$porcelain")
    dark = shade_split(under[2:-2], (P["pb"] + 10, -6), (cx + rx, y + 4), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$porcelain.shade", stroke="none")
    r.rect(P["tx0"] + 10, y - 2, cx + rx - P["tx0"] - 22, 3, "$seat", stroke="none")
    r.draw()
    part(r, J, "tank")
    tw, th = P["tx1"] - P["tx0"], P["y"] + 6 - P["tt"]
    box = [[P["tx0"], P["tt"]], [P["tx1"], P["tt"]], [P["tx1"], P["y"] + 6], [P["tx0"], P["y"] + 6]]
    r.poly(fillet(box, 4, n=2), "$porcelain")
    r.rect(P["tx0"] - 4, P["tt"] - P["cap"], tw + 8, P["cap"] + 4, "$porcelain", r=2)
    dark = shade_split(box, (P["tx0"], P["y"] - 2), (P["tx1"], P["y"] - 26), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$porcelain.shade", stroke="none")
    part(r, J, "handle")
    hx, hy = J["handle"]
    r.poly([[hx + 2, hy - 3], [hx - P["lev"], hy - 1], [hx - P["lev"], hy + 5], [hx + 2, hy + 3]], "$metal")
    r.rect(hx - 4, hy - 5, 9, 10, "$metal", r=1.5)
    part(r, J, "seat")
    part(r, J, "lid")
    pts, (lx, ly, lrx, lry, lt) = G.lid_closed()
    top = arc(lx, ly, lrx, lry, 180, 360, 6)
    low = arc(lx, ly + lt, lrx, lry, 0, 180, 6)
    r.poly(G.up(top + low), "$porcelain")
    band = arc(lx, ly, lrx - 1, lry - 1, 15, 165, 4) + arc(lx, ly + lt - 1, lrx - 1, lry - 1, 165, 15, 4)
    r.poly(G.up(band), "$porcelain.shade", stroke="none")
    r.draw("side")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    r.poly(G.up(fillet(G.lid_side(), 1.5, n=2)), "$porcelain")
    r.poly(G.up(G.crease()), "$porcelain.shade", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    cx, y, rx, ry = P["cx"], P["y"], P["rx"], P["ry"]
    part(r, J, "body")
    under = spline(G.under(), per=6, closed=False)
    hull = arc(cx, y, rx, ry, 180, 360, 20)[:-1] + under
    r.poly(smooth_pts(fillet(hull, 2), 2.5), "$porcelain", smooth=True)
    r.poly(smooth_pts(spline([[P["pf"], P["pt"] + 2], [P["pf"] - 2, -18], [P["ff"] - 2, -2],
                              [P["pf"] - 8, -4], [P["pf"] - 7, P["pt"] + 4]], per=5), 2),
           "$porcelain.shade", smooth=True, stroke="none")
    r.poly(smooth_pts(spline([[cx + rx * 0.9, y + 6], [cx + rx * 0.8, y + 18], [cx + rx * 0.55, y + 28],
                              [cx + rx * 0.62, y + 20]], per=5), 2), "$porcelain.shade", smooth=True,
           stroke="none")
    r.poly(smooth_pts(spline([[cx - rx * 0.55, y + 9], [cx - rx * 0.25, y + 14], [cx - rx * 0.1, y + 17],
                              [cx - rx * 0.3, y + 13]], per=5), 2), "$porcelain.light", smooth=True,
           stroke="none")
    r.ellipse(cx, y, rx - 3, ry - 2, "$seat")
    r.ellipse(cx + 3, y + 1, rx * 0.66, ry * 0.52, "$porcelain.shade")
    r.ellipse(cx + 7, y + 2.5, rx * 0.48, ry * 0.32, "$water")
    r.draw("side")
    side = G.side_top() + spline(G.under()[1:], per=6, closed=False)
    r.poly(smooth_pts(fillet(side, 3), 2.5), "$porcelain", smooth=True)
    r.poly(smooth_pts(spline([[P["pf"], P["pt"] + 2], [P["pf"] - 2, -18], [P["ff"] - 2, -2],
                              [P["pf"] - 8, -4], [P["pf"] - 7, P["pt"] + 4]], per=5), 2),
           "$porcelain.shade", smooth=True, stroke="none")
    r.rect(P["tx0"] + 6, y - 8, cx + rx - P["tx0"] - 10, 4, "$seat", r=1.5)
    r.draw()
    part(r, J, "tank")
    tw, th = P["tx1"] - P["tx0"], P["y"] + 6 - P["tt"]
    r.rect(P["tx0"], P["tt"], tw, th, "$porcelain", r=4)
    r.rect(P["tx0"] + 1, P["y"] - 6, tw - 2, 10, "$porcelain.shade", stroke="none")
    r.rect(P["tx0"] - 3, P["tt"] - P["cap"], tw + 6, P["cap"] + 3, "$porcelain", r=2)
    r.rect(P["tx0"] - 2, P["tt"] - P["cap"] + 1, tw + 4, 3, "$porcelain.light", stroke="none")
    r.rect(P["tx0"] + 5, P["tt"] + 12, 4, 26, "$porcelain.light", stroke="none")
    part(r, J, "handle")
    hx, hy = J["handle"]
    r.poly([[hx + 1, hy - 2], [hx - P["lev"], hy], [hx - P["lev"], hy + 4], [hx + 1, hy + 2]], "$metal")
    r.ellipse(hx, hy, 4, 4.5, "$metal")
    part(r, J, "seat")
    part(r, J, "lid")
    pts, (lx, ly, lrx, lry, lt) = G.lid_closed()
    r.poly(G.up(smooth_pts(pts, 2)), "$porcelain", smooth=True)
    band = arc(lx, ly, lrx - 1, lry - 1, 12, 168, 14) + arc(lx, ly + lt - 1, lrx - 1, lry - 1, 168, 12, 14)
    r.poly(G.up(band), "$porcelain.shade", stroke="none")
    gl = arc(lx - lrx * 0.2, ly - lry * 0.35, lrx * 0.45, lry * 0.25, 200, 250, 6)
    r.poly(G.up(gl + [[gl[-1][0], gl[-1][1] + 2.5], [gl[0][0] + 3, gl[0][1] + 1]]), "$porcelain.light",
           stroke="none")
    r.draw("side")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    r.poly(G.up(fillet(G.lid_side(), 1.5, n=2)), "$porcelain")
    r.draw()


COLOURS = {
    "rounded": {"porcelain": "#f2f5fa", "seat": "#ffffff", "water": "#8fd0ff", "metal": "#b8c4d2",
                "line": "#2f3a48"},
    "simple": {"porcelain": "#eef2f6", "seat": "#fbfcfd", "water": "#8cc8f5", "metal": "#b8c4d2",
               "line": "#4a5666"},
    "professional": {"porcelain": "#eceff3", "seat": "#f8f9fb", "water": "#a6cfe9", "metal": "#c4cad1",
                     "line": "#3c4652"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft white toy toilet, fat rounded tank and lid, soft shade on the pedestal",
        "simple": "a crisp cut-card white toilet, faceted rim and lid, straight-chord shades",
        "professional": "a clean white porcelain toilet at real ratios, thin line, seat ring edge, shade and gloss"}


def build(style: str) -> Rig:
    """One style of the toilet: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Toilet", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "lid": {"swap": "side"}, "lid_side": {"swap": "side"}})
    # the lid is drawn open (rest = the emoji's look); closed turns it down onto the seat about the hinge the
    # side view turns the drawing-less hinge_side pivot (lid_side hangs off it; the lid's side drawing is
    # empty)
    for view in ("", "@side"):
        sw = {"swap": "side"} if view else {}
        for st, a, h in (("open", 0, 0), ("closed", P["A"], 0), ("flush", 0, -30)):
            r.state(st + view, {"lid": {"rotate": 0 if view else a, **sw}, "lid_side": {"swap": "side" if view
                                                                                      else "plain"},
                                "hinge_side": {"rotate": a if view else 0}, "handle": {"rotate": h}})
    r.data["description"] = (f"{style.capitalize()} toilet, three-quarter view from the front right, tank on the "
                             f"left: {LOOK[style]}; side view; states open (lid up against the tank, the rest look), "
                             "closed (lid down on the seat) and flush (lever pressed). Household furniture: no "
                             "default motion. Part seat = the spot a sitter sits on (attach).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "toilet"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"toilet-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
