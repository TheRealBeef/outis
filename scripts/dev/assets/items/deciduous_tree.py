#!/usr/bin/env python3
"""Deciduous tree in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making
assets prompt): SKELETON, PROPS per style, one shared crown layout (LOBES), draw_<style>(r, J, P),
build(style). No own ground ellipse: asset plants cast the style's shadow.

    python scripts/dev/assets/items/deciduous_tree.py                        # every style: check sheets
    python scripts/dev/assets/items/deciduous_tree.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the trunk. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="deciduous_tree", name="deciduous tree", emoji="1F333", group="animals_nature", subgroup="plant-other",
            tags=["tree", "deciduous", "oak", "plant", "nature", "park"], kind="plant", template="plant",
            size_cm=800, drawn="side", main="leaf", tier=1, aliases=["tree", "oak tree", "broadleaf tree"])

SKELETON = {
    "roots": (None, -1, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 2, 0.1),
    "stem_3": ("stem_2", 1, 0.2), "leaf": ("stem_2", 4, 0.25),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "leaf": "leaf"}

PROPS = {
    "rounded": {"H": 160, "T": 50, "tw": 24, "bw": 30, "cw": 70, "flare": 24},
    "simple": {"H": 170, "T": 58, "tw": 20, "bw": 26, "cw": 64, "flare": 22},
    "professional": {"H": 180, "T": 70, "tw": 16, "bw": 25, "cw": 68, "flare": 18, "lr": 0.9},
}

LOBES = {
    "stem_2": [(-0.55, 0.2, 0.46), (-0.1, 0.32, 0.5), (0.3, 0.05, 0.5), (-0.4, -0.3, 0.48), (0.05, -0.2, 0.52), (0.45, -0.32, 0.4)],
    "stem_3": [(-0.05, -0.62, 0.46)],
    "leaf": [(0.62, 0.22, 0.4)],
}


def joints(P):
    H, T = P["H"], P["T"]
    ch = (H - T) / 2 + 4
    cy = -(T + ch - 10)
    J = {"roots": (0, 0), "stem_1": (0, -10), "stem_2": (0, -(T - 6)), "stem_3": (0, cy - ch * 0.35),
         "leaf": (P["cw"] * 0.4, cy + ch * 0.1), "_c": (0, cy), "_ch": ch}
    return J


def lobes(P, J, pid):
    """The pid's lobes as (cx, cy, r) in rig px."""
    cw, ch = P["cw"], J["_ch"]
    cx0, cy0 = J["_c"]
    k = P.get("lr", 1.0)
    return [(cx0 + u * cw, cy0 + v * ch, rr * cw * k) for u, v, rr in LOBES[pid]]


def underside(flat, sag=0.0, half=1.0):
    """The crown's lowest y per x: a flat line (sag 0) or a shallow bowl sagging sag px at x 0 (half = half
    width)."""
    return lambda x: flat + sag * max(0.0, 1 - (x / half) ** 2)


def _centre(circles):
    return sum(c[0] for c in circles) / len(circles), sum(c[1] for c in circles) / len(circles)


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def ground_shadow(r, P):
    """No own ellipse any more; library plants cast the style's ground shadow (cutout), so this only returns the
    roots part for chaining."""
    return r


def trunk_pts(P, top, curve=0.0):
    """Tapered trunk from the root flare (y -8) up to y top, a little narrower at the top."""
    bw, tw = P["bw"] / 2, P["tw"] / 2
    return [[-bw, 0], [-tw - curve, top / 2], [-tw, top], [tw, top], [tw + curve, top / 2], [bw, 0]]


def draw_simple(r, J, P):
    T, fl = P["T"], P["flare"]
    ground_shadow(part(r, J, "roots"), P).poly([[-fl, 0], [-P["bw"] / 2 + 2, -16], [P["bw"] / 2 - 2, -16], [fl, 0]], "$bark")
    top = -(T + 34)
    bw, tw = P["bw"] / 2, P["tw"] / 2 - 2
    part(r, J, "stem_1").poly([[-bw, 0], [-tw, top], [tw, top], [bw, 0]], "$bark")
    r.poly([[tw - 5, top], [tw, top], [bw, 0], [bw - 8, 0]], "$bark.shade", stroke="none")
    und = underside(-(T + 24))
    c2 = [(x, y, rr * 0.9) for x, y, rr in lobes(P, J, "stem_2")]
    body = facet_outline(c2, und, raw=True)
    part(r, J, "stem_2").poly(_simplify(body), "$leaf")
    r.poly(_simplify(arc(body, _centre(c2), -15, 165)), "$leaf.shade", stroke="none")
    part(r, J, "stem_3").poly(facet_outline(lobes(P, J, "stem_3")), "$leaf")
    c4 = lobes(P, J, "leaf")
    top = facet_outline(c4, und, raw=True)
    part(r, J, "leaf").poly(_simplify(top), "$leaf")
    r.poly(_simplify(arc(top, _centre(c4), -40, 100)), "$leaf.shade", stroke="none")


def facet(cx, cy, rr, sides=6):
    """Regular polygon round (cx, cy), corners left and right, flat top and bottom (corner radius rr x 1.04)."""
    k = rr * 1.04
    return [(cx + k * math.cos(2 * math.pi * i / sides), cy + k * math.sin(2 * math.pi * i / sides))
            for i in range(sides)]


def _ray_poly(polys, mx, my, a):
    dx, dy = math.cos(a), math.sin(a)
    best = 0.0
    for pg in polys:
        for (x1, y1), (x2, y2) in zip(pg, pg[1:] + pg[:1]):
            ex, ey = x2 - x1, y2 - y1
            den = dx * ey - dy * ex
            if abs(den) < 1e-9:
                continue
            t = ((x1 - mx) * ey - (y1 - my) * ex) / den
            u = ((x1 - mx) * dy - (y1 - my) * dx) / den
            if 0 <= u <= 1:
                best = max(best, t)
    return mx + dx * best, my + dy * best


def _simplify(pts, turn=4.0):
    """Keep only the corners of a densely sampled straight-sided outline: points where the direction turns by
    more than turn degrees (an open run keeps its two ends); rounded to 0.1 px."""
    closed = len(pts) > 2 and math.dist(pts[0], pts[-1]) < 2 * math.dist(pts[0], pts[1]) + 1

    def keep(i):
        if not closed and i in (0, len(pts) - 1):
            return True
        (ax, ay), (bx, by), (cx, cy) = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
        a1, a2 = math.atan2(by - ay, bx - ax), math.atan2(cy - by, cx - bx)
        return abs(math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)) > turn
    return [(round(x, 1), round(y, 1)) for i, (x, y) in enumerate(pts) if keep(i)]


def facet_outline(circles, under=None, n=360, raw=False):
    """Outline of a union of hexagons (one per lobe), sampled from the centre, underside clamped,
    straight runs merged into single facets (raw = the dense samples, for cutting shade facets first)."""
    polys = [facet(*c) for c in circles]
    mx, my = _centre(circles)
    pts = []
    for i in range(n):
        x, y = _ray_poly(polys, mx, my, 2 * math.pi * i / n)
        if under is not None:
            y = min(y, under(x))
        pts.append((x, y))
    return pts if raw else _simplify(pts)


def arc(pts, c, a0, a1):
    """Hard shade facet: the outline corners whose angle from c lies in a0..a1 (degrees, 0 = right, 90 = down),
    in order, closed by one straight cut."""
    def ang(p):
        return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))
    sel = [i for i, p in enumerate(pts) if a0 <= ang(p) <= a1 or a0 <= ang(p) - 360 <= a1 or a0 <= ang(p) + 360 <= a1]
    k = next((j for j in range(len(sel)) if sel[j - 1] != sel[j] - 1), 0)
    return [pts[i] for i in sel[k:] + sel[:k]]


def lit(circles, k=0.87, d=0.1):
    """The lit face of a lobe group: each lobe shrunk and moved to the top left (light at 315 degrees)."""
    return [(cx - rr * d, cy - rr * d, rr * k) for cx, cy, rr in circles]


def draw_professional(r, J, P):
    T, fl = P["T"], P["flare"]
    ground_shadow(part(r, J, "roots"), P).path(f"M{-fl},0 C{-fl + 8},-2 {-P['bw'] / 2 + 2},-6 {-P['bw'] / 2 + 3},-16 "
                             f"L{P['bw'] / 2 - 3},-16 C{P['bw'] / 2 - 2},-6 {fl - 8},-2 {fl},0 Z", "$bark")
    tw, bw = P["tw"] / 2, P["bw"] / 2
    part(r, J, "stem_1").poly([[-bw, 0], [-tw - 1.5, -T / 2], [-tw, -(T - 16)], [-28, -(T + 18)], [-22, -(T + 24)],
                               [-2, -(T - 4)], [27, -(T + 20)], [32, -(T + 14)], [tw, -(T - 12)], [tw + 1.5, -T / 2],
                               [bw, 0]], "$bark", smooth=True)
    r.poly([[tw - 1, -(T - 14)], [tw + 1.5, -T / 2], [bw - 1, -2], [bw - 8, -2], [tw - 5, -T / 2]], "$bark.shade",
           smooth=True, stroke="none")
    part(r, J, "stem_2")
    clumps(r, lobes(P, J, "stem_2"))
    gx, gy, gr = lit(lobes(P, J, "stem_2"))[3]
    r.ellipse(gx - gr * 0.1, gy - gr * 0.45, gr * 0.4, gr * 0.12, "$leaf.light", rotate=-28, stroke="none")
    part(r, J, "stem_3")
    clumps(r, lobes(P, J, "stem_3"))
    part(r, J, "leaf")
    clumps(r, lobes(P, J, "leaf"))


def clumps(r, circles):
    """Leaf clumps back to front (top first): each a shade disc (outlined: its edge is a colour change where it
    lies on the lit clumps behind) under its lit face (stroke none: lit on lit is no seam)."""
    for c, l in sorted(zip(circles, lit(circles)), key=lambda t: t[0][1]):
        r.circle(*c, "$leaf.shade")
        r.circle(*l, "$leaf", stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "bark": "#c98a4b", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "bark": "#c98a4b", "line": "#297032"},
    "professional": {"leaf": "#4e9a58", "bark": "#975f3c", "line": "#1f3e23"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("deciduous_tree")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Deciduous tree", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.replace('_', '-').capitalize()} deciduous tree (broadleaf, round crown), side "
                             "view; still roots, trunk (stem_1), crown (stem_2, stem_3, leaf) trails as it sways.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c",
                                                  "deciduous_tree"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"deciduous_tree-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
