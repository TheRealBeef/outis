#!/usr/bin/env python3
"""Anchor (a ship's anchor: ring, stock, shank, two curved arms with flukes) in every style from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: shank, stock, arms and flukes, one iron piece), prop (the ring, pivot at the shackle:
  ``float`` / ``sail`` swing it), rope_back / rope (empty main drawings: the rope behind and in front of the iron);
- ``PROPS``: proportions per style (ring, shank, stock, arm arc, flukes, rope path);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states plain / roped / hanging + colour variants.

    python scripts/dev/assets/items/anchor.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/anchor.py --style simple --save

Rig coords: y down, the crown on y 0, x 0 on the shank; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, fillet, spline, thick  # noqa: E402

META = dict(id="anchor", name="anchor", emoji="2693", group="travel_places", subgroup="transport-water",
            tags=["anchor", "ship's anchor", "nautical", "sea", "harbour", "port", "moor", "sailor", "navy", "marine"],
            kind="prop", template="object_rigid", drawn="side", main="iron", tier=2,
            motion="none", no_motion=["float", "sail"],
            aliases=["ship's anchor", "ships anchor"])

# part: (parent, z, std)
SKELETON = {"body": (None, 0, "body"), "prop": ("body", 1, "prop"), "rope_back": ("body", -1, None),
            "rope": ("body", 2, None)}

# ring: centre y, outer / inner radius; shank: top y, half width at top / crown; stock: y, half length, half width;
# arc: centre y, mid radius, half width at the crown / at the end, end angle; rope: half width
PROPS = {
    "rounded": {"ring": (-159, 25, 16), "shank": (-134, 10, 12), "stock": (-120, 37, 9), "arc": (-68, 55, 13, 10, 12),
                "rope": 4},
    "simple": {"ring": (-161, 20, 12.5), "shank": (-144, 8, 12), "stock": (-123, 44, 7.5), "arc": (-72, 60, 12, 8, 12),
               "rope": 4},
    "professional": {"ring": (-164, 16, 10.5), "shank": (-146, 5.5, 8.5), "stock": (-131, 46, 4.6),
                     "arc": (-76, 66, 10, 5, 10), "rope": 3.6},
}
SIZE = {"h": 120, "w": 108, "d": 20}
HANG = 130                                      # the taut rope's length above the ring


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def polar(cy, rad, deg):
    a = math.radians(deg)
    return [rad * math.cos(a), cy + rad * math.sin(a)]


def arms(P, a0, a1, n, k0=-1.0, k1=1.0):
    """The curved arms (or a strip of them) from angle a0 to a1 (90 = the crown): k0 / k1 = the strip's inner and
    outer edge, -1 .. 1 across the arm; the arm narrows towards its ends."""
    cy, rm, h0, h1, end = P["arc"]
    outer, inner = [], []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * i / n
        h = h0 + (h1 - h0) * abs(a - 90) / (90 - end)
        outer.append(polar(cy, rm + k1 * h, a))
        inner.append(polar(cy, rm + k0 * h, a))
    return outer + inner[::-1]


def mirror(pts):
    return [[-x, y] for x, y in pts[::-1]]


def rope_drawings(r, J, P, path, behind, fill):
    """The rope in both rope parts: "roped" (through the ring, round the shank, its end on the ground) and
    "hanging" (taut, straight up from the ring). ``behind``: the span of the path (shares) behind the iron."""
    ry, ro, _ri = P["ring"]
    w = 2 * P["rope"]
    curve = spline(path, per=8, closed=False)
    n = len(curve) - 1
    b0, b1 = (int(round(n * k)) for k in behind)
    part(r, J, "rope_back")
    r.draw("roped").poly(thick(curve[b0:b1 + 1], w), fill).draw()
    part(r, J, "rope")
    r.draw("roped")
    r.poly(thick(curve[:b0 + 2], w), fill)
    r.poly(thick(curve[b1:], w), fill)
    r.draw("hanging")
    r.poly(thick([[0, ry], [0, ry - HANG]], w), fill)
    knot = ry - ro - 1.6 * P["rope"]
    r.capsule([-P["rope"], knot], [P["rope"], knot], 1.5 * P["rope"], 1.5 * P["rope"], fill)
    r.draw()


def draw_rounded(r, J, P):
    ry, ro, ri = P["ring"]
    top, w0, w1 = P["shank"]
    sy, sl, sw = P["stock"]
    end = P["arc"][4]
    part(r, J, "body")
    r.capsule([0, top], [0, -14], w0, w1, "$iron")
    r.poly(even(arms(P, end, 180 - end, 30), 4), "$iron", smooth=True)
    r.capsule([-sl, sy], [sl, sy], sw, sw, "$iron")
    for s in (-1, 1):
        r.circle(s * sl, sy, sw + 4, "$iron")
        fluke = [[s * 60, -90], [s * 85, -52], [s * 32, -56]]
        r.poly(even(fillet(fluke, 9, 6), 3), "$iron", smooth=True)
    cy, rm, _h0, h1, _end = P["arc"]
    r.poly(crescent(0, cy, rm + h1 - 2, rm + h1 - 2, 22, 104, 9), "$iron.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    r.ring(0, ry, ro, ri, "$iron")
    rope_drawings(r, J, P, [[9, ry + 7], [25, ry + 18], [25, sy + 6], [0, -84], [-20, -62], [0, -42], [36, -26],
                            [70, -8], [96, -7]], (0.28, 0.52), "$rope")


def draw_simple(r, J, P):
    ry, ro, ri = P["ring"]
    top, w0, w1 = P["shank"]
    sy, sl, sw = P["stock"]
    end = P["arc"][4]
    part(r, J, "body")
    r.poly([[-w0, top], [w0, top], [w1, -12], [-w1, -12]], "$iron")
    r.poly(arms(P, end, 180 - end, 6), "$iron")
    r.poly(fillet([[-sl, sy - sw], [sl, sy - sw], [sl, sy + sw], [-sl, sy + sw]], 2, 3), "$iron")
    fluke = [[66, -98], [86, -56], [38, -62]]
    r.poly(fillet(fluke, 2.5, 3), "$iron")
    r.poly(fillet(mirror(fluke), 2.5, 3), "$iron")
    # one hard shade: the right half of the shank, the underside of the right arm, the outer half of its fluke
    r.poly([[1.5, sy + sw], [w0 + 0.6, sy + sw], [w1 - 1, -22], [1.5, -22]], "$iron.shade", stroke="none")
    r.poly(arms(P, end + 14, 90, 3, 0.1, 0.96), "$iron.shade", stroke="none")
    r.poly([[66.2, -95], [84.2, -57.4], [64, -60.6]], "$iron.shade", stroke="none")
    r.poly([[1.5, sy + 1], [sl - 0.5, sy + 1], [sl - 0.5, sy + sw - 0.4], [1.5, sy + sw - 0.4]], "$iron.shade", stroke="none")
    part(r, J, "prop")
    r.poly([polar(ry, ro, 22.5 + 45 * i) for i in range(8)], "$iron",
           holes=[[polar(ry, ri, 22.5 + 45 * i) for i in range(8)]])
    rope_drawings(r, J, P, [[6, ry + 5], [22, ry + 17], [24, sy + 4], [0, -86], [-24, -64], [0, -42], [38, -24],
                            [70, -7], [98, -6]], (0.28, 0.52), "$rope")


def draw_professional(r, J, P):
    ry, ro, ri = P["ring"]
    top, w0, w1 = P["shank"]
    sy, sl, sw = P["stock"]
    cy, rm, h0, _h1, end = P["arc"]
    part(r, J, "body")
    r.poly(fillet([[-w0, top - 3], [w0, top - 3], [w1, -14], [-w1, -14]], [4, 4, 0, 0], 4), "$iron")
    hull = arms(P, end, 180 - end, 36)
    drop = {16: 0.4, 17: 1.8, 18: 4.5, 19: 1.8, 20: 0.4}      # the crown runs out to a blunt point
    r.poly([[x, y + drop.get(i, 0)] for i, (x, y) in enumerate(hull)], "$iron")
    r.rect(-sl, sy - sw, 2 * sl, 2 * sw, "$iron", r=2)
    fl = fillet([[69, -105], [79, -82], [84, -57], [64, -62], [42, -68], [57, -84]], [1.5, 14, 3, 0, 3, 14], 5)
    r.poly(fl, "$iron")
    r.poly(mirror(fl), "$iron")
    for s in (-1, 1):
        r.circle(s * sl, sy, sw + 3.4, "$iron")
    r.poly([[2, sy + sw], [w0 + 0.2, sy + sw], [w1 - 1, -24], [2.5, -24]], "$iron.shade", stroke="none")
    r.poly(arms(P, end + 12, 94, 20, 0.2, 0.84), "$iron.shade", stroke="none")
    r.poly([[69.2, -102], [78.3, -82], [83, -58.4], [65, -62.6]], "$iron.shade", stroke="none")
    r.poly([[-sl + 4, sy + 1], [sl - 1, sy + 1], [sl - 1, sy + sw - 0.4], [-sl + 4, sy + sw - 0.4]], "$iron.shade",
           stroke="none")
    r.capsule([-w0 + 1.2, sy + 12], [-w1 + 4, -60], 1.4, 1.4, "$iron.light", stroke="none")
    r.poly(arms(P, 122, 156, 10, -0.45, 0.1), "$iron.light", stroke="none")
    part(r, J, "prop")
    r.ring(0, ry, ro, ri, "$iron")
    rope_drawings(r, J, P, [[0, ry + 3], [20, ry + 16], [22, sy + 4], [0, -92], [-20, -70], [0, -46], [36, -25],
                            [70, -5], [100, -4]], (0.28, 0.52), "$rope")


COLOURS = {
    "rounded": {"iron": "#3d8bff", "rope": "#f0b040", "line": "#143468"},
    "simple": {"iron": "#3d8bff", "rope": "#f0b040", "line": "#255399"},
    "professional": {"iron": "#3a6ea5", "rope": "#cf9f6e", "line": "#1f3a5a"},
}
FINISH = {                                      # iron, line
    "steel": {"rounded": ("#9aa3ad", "#2f3a48"), "simple": ("#9aa3ad", "#4a525c"),
              "professional": ("#9b9ea3", "#3a3f47")},
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#8c2a22"),
            "professional": ("#c94a3f", "#50201b")},
    "gold": {"rounded": ("#ffd23f", "#5a3a10"), "simple": ("#ffd23f", "#80621a"),
             "professional": ("#e2b843", "#5c4818")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat toy anchor of pills and a doughnut ring",
        "simple": "straight-cut bars, an eight-sided ring and sharp flukes",
        "professional": "a slim forged anchor with ball ends on the stock and curved palms"}


def build(style: str) -> Rig:
    P = PROPS[style]
    ry, ro, _ri = P["ring"]
    J = {"body": (0, -60), "prop": (0, ry + ro - 3), "rope_back": (0, ry), "rope": (0, ry)}
    r = Rig("Anchor", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("plain", {"rope": {"swap": "plain"}, "rope_back": {"swap": "plain"}})
    r.state("roped", {"rope": {"swap": "roped"}, "rope_back": {"swap": "roped"}})
    r.state("hanging", {"rope": {"swap": "hanging"}, "rope_back": {"swap": "plain"}})
    r.variant("finish", "blue", colours={k: COLOURS[style][k] for k in ("iron", "line")})
    for name, tone in FINISH.items():
        r.variant("finish", name, colours={"iron": tone[style][0], "line": tone[style][1]})
    r.ground(centre=False)
    r.data["description"] = (f"{style.capitalize()} ship's anchor standing on its crown: {LOOK[style]}; states plain, "
                             "roped (a rope through the ring, round the shank, its end on the ground) and hanging "
                             "(a taut rope straight up from the ring: lowered from a ship); finish blue, steel, red "
                             "or gold; the ring swings in float.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I4", "anchor"),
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
        sheet.save(os.path.join(a.out, f"anchor-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
