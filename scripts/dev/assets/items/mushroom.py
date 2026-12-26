#!/usr/bin/env python3
"""Mushroom in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A toadstool seen from the side: a
domed red cap with white spots over a thick cream stalk with a skirt ring, the cream gills showing under the
cap rim.

- ``SKELETON``: body (root: the stalk, pivot on the ground) + prop (the cap, pivot where it sits on the stalk top)
  + gills (under the cap, behind the stalk); the cap rides the stalk, so a prop sway wobbles it there;
- ``PROPS``: proportions per style (cap width / height, stalk top, stalk widths, ring);
- ``draw_<style>(r, J, P)``: that style's own shapes, plus the "button" drawings (a young closed cap);
- ``build(style)``: skeleton + drawing + metadata + states (open / button) + the brown cap variant.

    python scripts/dev/assets/items/mushroom.py                        # every style: check sheets
    python scripts/dev/assets/items/mushroom.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stalk. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, fillet, in_px  # noqa: E402

META = dict(id="mushroom", name="mushroom", emoji="1F344", group="animals_nature", subgroup="plant-other", tier=1,
            tags=["mushroom", "toadstool", "fungus", "forest", "nature", "autumn", "fairy tale"], kind="plant",
            template="object_rigid", drawn="side", main="cap", aliases=["toadstool", "fungus", "fly agaric"])
SIZE = {"h": 12, "w": 11}

SKELETON = {"body": (None, 0), "gills": ("prop", -2), "prop": ("body", 2)}

PROPS = {
    "rounded": {"W": 146, "CH": 74, "ST": 76, "rim": 6, "gh": 12, "sw0": 21, "sw1": 26, "bulb": 4, "ry": 22,
                "rw": 7, "BW": 96, "BH": 78},
    "simple": {"W": 138, "CH": 66, "ST": 84, "rim": 6, "gh": 11, "sw0": 17, "sw1": 22, "bulb": 3, "ry": 22,
               "rw": 7, "BW": 88, "BH": 70},
    "professional": {"W": 124, "CH": 54, "ST": 94, "rim": 7, "gh": 10, "sw0": 12, "sw1": 15, "bulb": 6, "ry": 24,
                     "rw": 6, "BW": 74, "BH": 62},
}
BUTTON_STALK = 0.45


def joints(P):
    return {"body": (0, 0), "prop": (0, -P["ST"]), "gills": (0, -P["ST"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std={"body": "body", "prop": "prop"}.get(pid), z=z)


def dome_pts(cx, rim_y, w, h, k=24, bow=0.0, squash=1.0):
    """A cap dome: the top half of an ellipse from the left rim over to the right rim (rim at ``rim_y``), then the
    underside back, bowed up by ``bow`` px in the middle. ``squash`` < 1 flattens the crown (a fly agaric)."""
    pts = []
    for j in range(k + 1):
        a = math.pi * j / k
        s = math.sin(a)
        pts.append((round(cx - w / 2 * math.cos(a), 2), round(rim_y - h * (s ** squash), 2)))
    for j in range(1, k // 2):
        t = j / (k // 2)
        pts.append((round(cx + w / 2 - w * t, 2), round(rim_y - bow * math.sin(math.pi * t), 2)))
    return pts


def stalk_pts(P, n=8):
    """The stalk outline (right side down, left side up): the top under the gills, a slight waist, the bulb on
    the ground."""
    ST, a, b, bulb = P["ST"], P["sw0"], P["sw1"], P["bulb"]
    right = []
    for j in range(n + 1):
        t = j / n
        w = a + (b - a) * t + bulb * max(0.0, (t - 0.7) / 0.3) ** 1.5 * (1 - max(0.0, (t - 0.94) / 0.06) * 0.35)
        right.append((round(w, 2), round(-(ST + 6) * (1 - t), 2)))
    right[-1] = (round(right[-1][0] - 2, 2), 0.0)
    left = [(-x, y) for x, y in reversed(right)]
    return right + left


def spots_at(P, rim_y):
    """Spot centres and radii (share of the cap): a scatter over the dome, none on the rim."""
    W, CH = P["W"], P["CH"]
    return [(-0.28 * W, rim_y - 0.48 * CH, 0.075 * W), (0.02 * W, rim_y - 0.78 * CH, 0.09 * W),
            (0.27 * W, rim_y - 0.5 * CH, 0.07 * W), (-0.07 * W, rim_y - 0.36 * CH, 0.05 * W),
            (-0.4 * W, rim_y - 0.16 * CH, 0.04 * W), (0.39 * W, rim_y - 0.18 * CH, 0.04 * W)]


def draw_rounded(r, J, P):
    ST, W, CH, rim = P["ST"], P["W"], P["CH"], P["rim"]
    rim_y = -ST + rim
    part(r, J, "body")
    st = stalk_pts(P)
    r.poly(even(fillet(st, 8), 3), "$stalk", smooth=True)
    ry, rw = -ST + P["ry"], P["rw"]
    w_ring = P["sw0"] + (P["sw1"] - P["sw0"]) * (P["ry"] / ST)
    r.poly(even(fillet([(-w_ring - rw, ry + 9), (-w_ring - 1, ry - 7), (w_ring + 1, ry - 7), (w_ring + rw, ry + 9),
                        (w_ring + rw - 2, ry + 14), (0, ry + 12), (-w_ring - rw + 2, ry + 14)], 5), 2), "$stalk",
           smooth=True)
    part(r, J, "gills").ellipse(0, rim_y - 1, W / 2 - 8, P["gh"], "$gill")
    r.draw("button")
    r.draw()
    part(r, J, "prop")
    cap = dome_pts(0, rim_y, W, CH, k=28, bow=3)
    r.poly(even(fillet(cap, 10), 3), "$cap", smooth=True)
    r.poly(crescent(0, rim_y - 2, W / 2 - 6, CH - 6, -62, -4, 13), "$cap.shade", smooth=True, stroke="none")
    for x, y, rad in spots_at(P, rim_y):
        r.ellipse(round(x, 2), round(y, 2), round(rad, 2), round(rad * 0.86, 2), "$spot", stroke="none")
    r.draw("button")
    bw, bh = P["BW"], P["BH"]
    bcap = dome_pts(0, rim_y + 4, bw, bh, k=28, bow=4)
    r.poly(even(fillet(bcap, 12), 3), "$cap", smooth=True)
    r.poly(crescent(0, rim_y + 2, bw / 2 - 6, bh - 6, -62, -4, 11), "$cap.shade", smooth=True, stroke="none")
    for x, y, rad in ((-0.2 * bw, rim_y - 0.45 * bh, 0.1 * bw), (0.12 * bw, rim_y - 0.72 * bh, 0.11 * bw),
                      (0.26 * bw, rim_y - 0.3 * bh, 0.07 * bw)):
        r.ellipse(round(x, 2), round(y, 2), round(rad, 2), round(rad * 0.86, 2), "$spot", stroke="none")
    r.draw()


def facet_dome(rim_y, w, h, n=8, bow=0.0):
    pts = [(round(-w / 2 * math.cos(math.pi * j / n), 2), round(rim_y - h * math.sin(math.pi * j / n) ** 0.85, 2))
           for j in range(n + 1)]
    return pts + ([(round(w * 0.22, 2), round(rim_y - bow, 2)), (round(-w * 0.22, 2), round(rim_y - bow, 2))]
                  if bow else [])


def facet_spot(x, y, rad, n=6, turn=15):
    return [(round(x + rad * math.cos(math.radians(turn + 360 * j / n)), 2),
             round(y + rad * 0.88 * math.sin(math.radians(turn + 360 * j / n)), 2)) for j in range(n)]


def draw_simple(r, J, P):
    ST, W, CH, rim = P["ST"], P["W"], P["CH"], P["rim"]
    rim_y = -ST + rim
    part(r, J, "body")
    a, b = P["sw0"], P["sw1"]
    st = [(a, -ST - 6), (b, -8), (b + P["bulb"], -3), (b + P["bulb"] - 3, 0), (-b - P["bulb"] + 3, 0),
          (-b - P["bulb"], -3), (-b, -8), (-a, -ST - 6)]
    r.poly(st, "$stalk")
    _, dark = chord_split(st, (a * 0.25, 0), (a * 0.7, -ST - 10), least=5)
    if dark:
        r.poly(dark, "$stalk.shade", stroke="none")
    ry, rw = -ST + P["ry"], P["rw"]
    w_ring = a + (b - a) * (P["ry"] / ST)
    ring = [(-w_ring - rw, ry + 10), (-w_ring, ry - 5), (w_ring, ry - 5), (w_ring + rw, ry + 10)]
    r.poly(ring, "$stalk")
    part(r, J, "gills").poly([(-W / 2 + 7, rim_y - 2), (W / 2 - 7, rim_y - 2), (W / 2 - 16, rim_y + P["gh"]),
                              (-W / 2 + 16, rim_y + P["gh"])], "$gill")
    r.draw("button")
    r.draw()
    part(r, J, "prop")
    cap = facet_dome(rim_y, W, CH, n=8)
    r.poly(cap, "$cap")
    _, dark = chord_split(cap, (-W * 0.05, rim_y + 4), (W * 0.55, rim_y - CH * 0.95), least=6)
    if dark:
        r.poly(dark, "$cap.shade", stroke="none")
    for x, y, rad in spots_at(P, rim_y):
        r.poly(facet_spot(x, y, rad * 1.05), "$spot", stroke="none")
    r.draw("button")
    bw, bh = P["BW"], P["BH"]
    bcap = facet_dome(rim_y + 4, bw, bh, n=8)
    r.poly(bcap, "$cap")
    _, dark = chord_split(bcap, (-bw * 0.05, rim_y + 8), (bw * 0.55, rim_y + 4 - bh * 0.95), least=6)
    if dark:
        r.poly(dark, "$cap.shade", stroke="none")
    for x, y, rad in ((-0.2 * bw, rim_y - 0.45 * bh, 0.1 * bw), (0.1 * bw, rim_y - 0.72 * bh, 0.11 * bw),
                      (0.25 * bw, rim_y - 0.3 * bh, 0.07 * bw)):
        r.poly(facet_spot(x, y, rad), "$spot", stroke="none")
    r.draw()


# ── professional (clipart): a real fly agaric: a broad low dome with a slightly curled rim, white warts, a
# hard shade on the lower right and a light streak top left; slim cream stalk with a hanging skirt and a bulb
# base, cream gills with fine shade lines under the rim ──

def draw_professional(r, J, P):
    ST, W, CH, rim = P["ST"], P["W"], P["CH"], P["rim"]
    rim_y = -ST + rim
    part(r, J, "body")
    st = stalk_pts(P, n=10)
    r.poly(even(st, 3), "$stalk", smooth=True)
    a, b = P["sw0"], P["sw1"]
    r.poly([(a * 0.35, -ST - 4), (a - 2, -ST - 4), (b - 2, -14), (b * 0.5, -6)], "$stalk.shade", stroke="none")
    ry, rw = -ST + P["ry"], P["rw"]
    w_ring = a + (b - a) * (P["ry"] / ST)
    # the skirt: hangs from the stalk, its hem wider and wavy
    r.path(f"M{-w_ring + 1},{ry - 6} L{w_ring - 1},{ry - 6} C{w_ring + rw * 0.6},{ry} {w_ring + rw},{ry + 8} "
           f"{w_ring + rw - 1},{ry + 12} C{w_ring * 0.4},{ry + 9} {-w_ring * 0.4},{ry + 13} {-w_ring - rw + 1},{ry + 12} "
           f"C{-w_ring - rw},{ry + 8} {-w_ring - rw * 0.6},{ry} {-w_ring + 1},{ry - 6} Z", "$ring")
    r.path(f"M{-w_ring - rw + 3},{ry + 9} C{-w_ring * 0.4},{ry + 10} {w_ring * 0.4},{ry + 6} {w_ring + rw - 2},{ry + 8} "
           f"L{w_ring + rw - 3},{ry + 10.5} C{w_ring * 0.4},{ry + 8} {-w_ring * 0.4},{ry + 12} {-w_ring - rw + 3},"
           f"{ry + 10.5} Z", "$ring.shade", stroke="none")
    part(r, J, "gills").ellipse(0, rim_y - 1, W / 2 - 5, P["gh"], "$gill")
    for k in range(-5, 6):
        x = k * (W / 2 - 12) / 5.5
        y0 = rim_y + P["gh"] * 0.9 * math.sqrt(max(0.0, 1 - (x / (W / 2 - 5)) ** 2)) - 1.5
        r.poly([(round(x * 0.2, 2), rim_y - 1), (round(x - 0.9, 2), round(y0, 2)), (round(x + 0.9, 2), round(y0, 2))],
               "$gill.shade", stroke="none")
    r.draw("button")
    r.draw()
    part(r, J, "prop")
    cap = dome_pts(0, rim_y, W, CH, k=32, bow=3, squash=0.8)
    r.poly(even(fillet(cap, 4), 3), "$cap", smooth=True)
    r.poly(crescent(0, rim_y - 1, W / 2 - 3, CH - 3, -70, -2, 11), "$cap.shade", smooth=True, stroke="none")
    r.poly([(-W * 0.48, rim_y - 1), (W * 0.48, rim_y - 1), (W * 0.47, rim_y - 5), (0, rim_y - 7),
            (-W * 0.47, rim_y - 5)], "$cap.shade", stroke="none")
    r.ellipse(round(-W * 0.2, 2), round(rim_y - CH * 0.78, 2), W * 0.13, CH * 0.06, "$cap.light", rotate=-22,
              stroke="none")
    for x, y, rad in spots_at(P, rim_y):
        r.ellipse(round(x, 2), round(y, 2), round(rad * 0.82, 2), round(rad * 0.58, 2), "$spot",
                  rotate=round(x / W * 30, 1))
    r.draw("button")
    bw, bh = P["BW"], P["BH"]
    bcap = dome_pts(0, rim_y + 4, bw, bh, k=32, bow=4)
    r.poly(even(fillet(bcap, 5), 3), "$cap", smooth=True)
    r.poly(crescent(0, rim_y + 2, bw / 2 - 3, bh - 3, -70, -2, 9), "$cap.shade", smooth=True, stroke="none")
    r.ellipse(round(-bw * 0.18, 2), round(rim_y + 4 - bh * 0.8, 2), bw * 0.13, bh * 0.06, "$cap.light", rotate=-30,
              stroke="none")
    for x, y, rad in ((-0.2 * bw, rim_y - 0.45 * bh, 0.09 * bw), (0.1 * bw, rim_y - 0.72 * bh, 0.1 * bw),
                      (0.26 * bw, rim_y - 0.3 * bh, 0.07 * bw)):
        r.ellipse(round(x, 2), round(y, 2), round(rad * 0.82, 2), round(rad * 0.6, 2), "$spot")
    r.draw()


COLOURS = {
    "rounded": {"cap": "#e8443a", "spot": "#fff8ec", "stalk": "#fff3dc", "gill": "#f2d6a8", "line": "#5a1410"},
    "simple": {"cap": "#e8443a", "spot": "#fff8ec", "stalk": "#fff3dc", "gill": "#efd2a2", "line": "#8c2620"},
    "professional": {"cap": "#c94a3f", "spot": "#f8f3e8", "stalk": "#f3e8d2", "ring": "#f8efdc", "gill": "#e8d3ad",
                     "line": "#501d19"},
}
VARIANTS = {
    "rounded": {"brown": {"cap": "#c98a4b", "spot": "#e2b582", "line": "#4a2a10"}},
    "simple": {"brown": {"cap": "#c98a4b", "spot": "#dfb07e", "line": "#7a4e24"}},
    "professional": {"brown": {"cap": "#975f3c", "spot": "#b98760", "line": "#3d2618"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft red dome with big round white spots on a chunky cream stalk with a soft skirt",
        "simple": "a faceted red dome with hexagon spots and a straight chord shade on a tapered stalk with a "
                  "trapezoid skirt",
        "professional": "a broad red fly-agaric cap with white warts, shade and gloss, cream gills, a slim stalk "
                        "with a hanging skirt and a bulb base"}


def states(r, P):
    drop = P["ST"] * (1 - BUTTON_STALK)
    r.state("open", {"body": {"scale_y": 1.0}, "prop": {"swap": "plain", "y": 0},
                     "gills": {"swap": "plain"}})
    r.state("button", {"body": {"scale_y": BUTTON_STALK}, "prop": {"swap": "button", "y": in_px(round(drop, 2))},
                       "gills": {"swap": "button"}})


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Mushroom", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    states(r, P)
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} mushroom (toadstool), side view: {LOOK[style]}; the stalk "
                             "(body) stands on the ground, the cap (prop) rides its top and the gills (under the "
                             "rim) go with it; states open (grown) / button (young, closed cap on a short stalk); "
                             "colour variant brown (red default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "mushroom"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mushroom-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
