#!/usr/bin/env python3
"""Hindu temple (a North Indian mandir) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/
Making assets).

- ``SKELETON``: body (root, on y 0: stepped plinth with a front stair, a pillared hall, a tall curved spire between two
  lower ones, each with a ribbed disc and a golden pot finial) + door_l / door_r (the two leaves, each jointed at its
  jamb: states closed / open) + prop (the pennant on the tallest spire, jointed at its pole) + deck (drawing-less:
  the plinth's top, where people stand), the same in every style;
- ``PROPS``: proportions per style (plinth steps, hall, spires, door, pole and pennant);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lit variant.

    python scripts/dev/assets/items/hindu_temple.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/hindu_temple.py --style simple --save

Large scenery (place-religious): no root motion; the leaves fold back against their jambs.

Styles differ by shape language: rounded = plump beehive spires with bun discs on a soft hall; simple = faceted spires
with straight bands, one straight-chord shade each; professional = slim ribbed spires at real ratios with small spires
clustered on their shoulders, bracketed pillars and panelled doors.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, band, clip, even, fillet, spline  # noqa: E402

META = dict(id="hindu_temple", name="Hindu temple", emoji="1F6D5", group="travel_places", subgroup="place-religious",
            kind="place", template="object_rigid", size_cm={"h": 3000, "w": 2550}, drawn="side", main="stone", tier=3,
            tags=["temple", "hindu", "mandir", "hinduism", "india", "indian", "shikhara", "worship", "religion",
                  "building", "place"],
            aliases=["mandir", "indian temple", "shikhara temple"])

SKELETON = {"body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1), "prop": ("body", -1), "deck": ("body", 1)}

# steps = [(half width, top y), ...] from the ground up; hall = (wall half width, roof half width, roof bottom y, roof
# top y); a spire = (half width at the foot, at the neck, neck y); side = x of the lower spires; door = (half width,
# height of the leaves, arch apex above them); stair = half width; pole = (top y, half width); flag = (length, height)
PROPS = {
    "rounded": {"steps": [(82, -11), (72, -22)], "hall": (62, 68, -62, -73), "main": (31, 12, -139),
                "low": (19, 8, -107), "side": 46, "door": (12, 25, 9), "stair": 20, "pole": (-194, 2.8),
                "flag": (30, 19)},
    "simple": {"steps": [(82, -10), (72, -21)], "hall": (62, 69, -62, -72), "main": (30, 11, -140),
               "low": (18, 7, -107), "side": 46, "door": (12, 25, 10), "stair": 20, "pole": (-194, 2.7),
               "flag": (30, 18)},
    "professional": {"steps": [(82, -7), (76, -14), (70, -21)], "hall": (62, 67, -57, -66), "main": (27, 9, -146),
                     "low": (16, 6, -105), "side": 45, "door": (10, 22, 8), "stair": 16, "pole": (-194, 1.4),
                     "flag": (25, 15)},
}


def joints(P):
    gw, gh, _ = P["door"]
    top, fh = P["steps"][-1][1], P["flag"][1]
    return {"body": (0, 0), "door_l": (-gw, top - gh / 2), "door_r": (gw, top - gh / 2),
            "prop": (0, P["pole"][0] + 2 + fh / 2), "deck": (0, top)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "prop") else None, z=z)


def leaves(r, J, P):
    """Both door leaves in turn: (side of the middle line, width, height, y of the top), drawn in rig coords."""
    gw, gh, _ = P["door"]
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        yield s, gw, gh, P["steps"][-1][1] - gh




def puff(r, pts, rad, fill, **kw):
    r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def arch(x, y0, hw, h, rise, n=6):
    """A round-topped opening on y0 (its foot), its jambs h high, its crown `rise` above them."""
    import math
    top = [[x - hw * math.cos(math.pi * i / n), y0 - h - rise * math.sin(math.pi * i / n)] for i in range(n + 1)]
    return [[x - hw, y0], *top, [x + hw, y0]]


def curve(foot, neck, y0, y1, bulge, per=6):
    """Half widths of a curved spire from its foot (y0) to its neck (y1): upright below, leaning in towards the top."""
    d = y1 - y0
    return [(y, w) for w, y in spline([[foot, y0], [foot - (foot - neck) * (0.28 - bulge), y0 + d * 0.38],
                                       [foot - (foot - neck) * (0.66 - bulge), y0 + d * 0.74], [neck, y1]],
                                      per=per, closed=False)]


def cast(r, P, y0, prof, wide, round_=False):
    """The tall spire's shade on the two lower ones: its outline `wide` px wider, kept inside each of them."""
    lf, ln, ly = P["low"]
    lf -= 1.5
    for s in (-1, 1):
        x = s * P["side"]
        low = [[x - lf, y0], [x - lf * 0.9, y0 + (ly - y0) * 0.4], [x - ln, ly], [x + ln, ly],
               [x + lf * 0.9, y0 + (ly - y0) * 0.4], [x + lf, y0]]
        pts = clip(band([(y, w + wide) for y, w in prof]), low)
        if len(pts) > 2:
            r.poly(even(fillet(pts, 1.5), 2) if round_ else pts, "$stone.shade", smooth=round_, stroke="none")


# rounded ------------------------------------------------------------------------------------------------------------

def spire_rounded(r, x, foot, neck, y0, y1, k):
    prof = curve(foot, neck, y0, y1, 0.1)
    r.poly(even(fillet(band(prof, x), 4), 3), "$stone", smooth=True)
    half = dict((round(y, 2), w) for y, w in prof)
    ys = sorted(half)

    def hw(y):
        return half[min(ys, key=lambda v: abs(v - y))]
    d = y1 - y0
    for t in ((0.3, 0.62) if k < 1 else (0.24, 0.5, 0.75)):
        y = y0 + d * t
        w = hw(y) - 5.5
        r.rrect(x - w, y - 2.8, 2 * w, 5.6, 2.8, "$stone.shade", stroke="none")
    r.rrect(x - neck - 5 * k, y1 - 6 * k, 2 * neck + 10 * k, 11 * k, 5.5 * k, "$gold")
    r.ellipse(x, y1 - 13 * k, 7.5 * k, 8 * k, "$gold")


def draw_rounded(r, J, P):
    hw, rw, hb, ht = P["hall"]
    gw, gh, rise = P["door"]
    (w1, y1), (w2, y2) = P["steps"]
    mf, mn, my = P["main"]
    lf, ln, ly = P["low"]
    py, pw = P["pole"]
    part(r, J, "prop")
    fl, fh = P["flag"]
    puff(r, [[-1, py + 2], [fl, py + 2 + fh * 0.5], [-1, py + 2 + fh]], [1, 5, 1], "$flag")
    part(r, J, "body")
    r.capsule([0, py], [0, my - 14], pw, fill="$gold")
    for s in (-1, 1):
        spire_rounded(r, s * P["side"], lf, ln, ht + 5, ly, 0.75)
    cast(r, P, ht + 3, curve(mf, mn, ht + 5, my, 0.1), 6, True)
    spire_rounded(r, 0, mf, mn, ht + 5, my, 1)
    r.rrect(-hw + 3, ht - 5.6, 2 * hw - 6, 9, 2.8, "$stone.shade", stroke="none")
    r.poly(even(arch(0, ht + 4, 9, 10, 9), 2), "$niche", smooth=True, stroke="none")
    r.rrect(-hw, hb - 3, 2 * hw, y2 - hb + 8, 2, "$wall")
    for x in (-36, 36):
        r.poly(even(arch(x, y2 + 1, 9, 18, 9), 2), "$niche", smooth=True, stroke="none")
    r.rrect(-rw, ht, 2 * rw, hb - ht, 5, "$stone")
    r.rrect(-hw + 2, hb - 1, 2 * hw - 4, 5.6, 1, "$wall.shade", stroke="none")
    for x in (-57.5, -20, 20, 57.5):
        r.rrect(x - 4.5, hb - 2, 9, y2 - hb + 4, 2, "$stone", stroke="none")
        r.rrect(x - 7, hb - 2, 14, 6, 3, "$stone", stroke="none")
    r.poly(even(arch(0, y2 + 1, gw + 0.5, gh, rise), 2), "$niche", smooth=True, stroke="none")
    r.rrect(-w2, y2, 2 * w2, -y2 - 4, 5, "$stone")
    r.rrect(-w1, y1, 2 * w1, -y1, 5, "$stone")
    r.rrect(-w2 + 4, y1 - 5, 2 * w2 - 8, 5.6, 2.8, "$stone.shade", stroke="none")
    st = P["stair"]
    r.rrect(-st, y2, 2 * st, -y2 - 3, 2, "$wall", stroke="none")
    for y in (y2 + 2, y2 + 12):
        r.rrect(-st, y + 1, 2 * st, 5.6, 1, "$wall.shade", stroke="none")
    for s, gw, gh, y0 in leaves(r, J, P):
        r.rect(min(0, s * gw), y0, gw, gh, "$wood", stroke="none")
        r.circle(s * 4.4, y0 + gh * 0.5, 2.7, "$gold", stroke="none")


# simple -------------------------------------------------------------------------------------------------------------

def spire_simple(r, x, foot, neck, y0, y1, k):
    d = y1 - y0
    prof = [(y0, foot), (y0 + d * 0.34, foot * 0.93), (y0 + d * 0.7, foot * 0.7), (y1, neck)]
    r.poly(band(prof, x), "$stone")
    r.poly([[x + foot * 0.3, y0], [x + neck, y1], [x + foot * 0.7, y0 + d * 0.7], [x + foot * 0.93, y0 + d * 0.34],
            [x + foot, y0]], "$stone.shade", stroke="none")
    for t, w in ((0.34, 0.93), (0.7, 0.7)):
        y = y0 + d * t
        r.poly([[x - foot * w + 3, y - 2.7], [x + foot * w - 3, y - 2.7], [x + foot * w - 3, y + 3],
                [x - foot * w + 3, y + 3]], "$wall", stroke="none")
    w, h = neck + 5 * k, 5 * k
    r.poly([[x - w + 3 * k, y1 - h], [x + w - 3 * k, y1 - h], [x + w, y1], [x + w - 3 * k, y1 + h],
            [x - w + 3 * k, y1 + h], [x - w, y1]], "$gold")
    a, b = y1 - h + 1, y1 - 20 * k
    r.poly([[x - 4 * k, a], [x - 7.5 * k, a - 7 * k], [x - 3 * k, b], [x + 3 * k, b], [x + 7.5 * k, a - 7 * k],
            [x + 4 * k, a]], "$gold")


def draw_simple(r, J, P):
    hw, rw, hb, ht = P["hall"]
    gw, gh, rise = P["door"]
    (w1, y1), (w2, y2) = P["steps"]
    mf, mn, my = P["main"]
    lf, ln, ly = P["low"]
    py, pw = P["pole"]
    part(r, J, "prop")
    fl, fh = P["flag"]
    r.poly([[0, py + 2], [fl, py + 2 + fh * 0.5], [0, py + 2 + fh]], "$flag")
    part(r, J, "body")
    r.rect(-pw, py - 2, 2 * pw, my - 12 - py, "$gold")
    for s in (-1, 1):
        spire_simple(r, s * P["side"], lf, ln, ht + 3, ly, 0.75)
    d = my - ht - 3
    cast(r, P, ht + 3, [(ht + 3, mf), (ht + 3 + d * 0.34, mf * 0.93), (ht + 3 + d * 0.7, mf * 0.7), (my, mn)], 6)
    spire_simple(r, 0, mf, mn, ht + 3, my, 1)
    r.rect(-hw + 4, ht - 5.4, 2 * hw - 8, 8, "$stone.shade", stroke="none")
    r.poly([[-8, ht + 3], [-8, ht - 9], [0, ht - 18], [8, ht - 9], [8, ht + 3]], "$niche", stroke="none")
    r.rect(-hw, hb - 3, 2 * hw, y2 - hb + 6, "$wall")
    for x in (-37, 37):
        r.poly([[x - 9, y2], [x - 9, y2 - 19], [x, y2 - 28], [x + 9, y2 - 19], [x + 9, y2]], "$niche", stroke="none")
    r.poly([[-rw, hb], [-rw + 4, ht], [rw - 4, ht], [rw, hb]], "$stone")
    r.poly([[rw - 34, hb], [rw - 18, ht], [rw - 4, ht], [rw, hb]], "$stone.shade", stroke="none")
    for x in (-57.5, -20, 20, 57.5):
        r.poly([[x - 7, hb - 1], [x + 7, hb - 1], [x + 4.5, hb + 6], [x + 4.5, y2 + 1], [x - 4.5, y2 + 1],
                [x - 4.5, hb + 6]], "$stone", stroke="none")
    r.poly([[-gw, y2], [-gw, y2 - gh], [0, y2 - gh - rise], [gw, y2 - gh], [gw, y2]], "$niche", stroke="none")
    r.rect(-w2, y2, 2 * w2, -y2 - 4, "$stone", r=1.5)
    r.rect(-w1, y1, 2 * w1, -y1, "$stone", r=1.5)
    r.poly([[w2 - 24, y1], [w2 - 13, y2], [w2, y2], [w2, y1]], "$stone.shade", stroke="none")
    r.poly([[w1 - 24, 0], [w1 - 13, y1], [w1, y1], [w1, 0]], "$stone.shade", stroke="none")
    st = P["stair"]
    r.poly([[-st, y2], [st, y2], [st + 5, 0], [-st - 5, 0]], "$wall", stroke="none")
    for y, e in ((y2 + 4.5, 1.5), (y2 + 13, 3.5)):
        r.rect(-st - e, y, 2 * (st + e), 5.4, "$wall.shade", stroke="none")
    for s, gw, gh, y0 in leaves(r, J, P):
        r.rect(min(0, s * gw), y0, gw, gh, "$wood", stroke="none")
        r.rect(s * 4.6 - 2.7, y0 + 8, 5.4, 8, "$gold", stroke="none")


# professional -------------------------------------------------------------------------------------------------------

def spire_pro(r, x, foot, neck, y0, y1, k, bands):
    prof = curve(foot, neck, y0, y1, 0.08, per=5)
    r.poly(band(prof, x), "$stone")
    r.poly([[x + w, y] for y, w in prof] + [[x + w * 0.52, y] for y, w in reversed(prof)], "$stone.shade",
           stroke="none")
    r.poly([[x - w * 0.8, y] for y, w in prof[1:-1]] + [[x - w * 0.56, y] for y, w in reversed(prof[1:-1])],
           "$stone.light", stroke="none")
    for i in range(1, bands + 1):
        y, w = prof[round(i * (len(prof) - 1) / (bands + 1))]
        r.rect(x - w + 0.8, y - 1.4, 2 * w - 1.6, 2.8, "$band", stroke="none")
    r.rrect(x - neck - 3.5 * k, y1 - 3.5 * k, 2 * neck + 7 * k, 7 * k, 3.4 * k, "$gold")
    pot = [(y1 - 3 * k, 2.6 * k), (y1 - 6 * k, 5.6 * k), (y1 - 9 * k, 5.6 * k), (y1 - 12 * k, 2.4 * k),
           (y1 - 14 * k, 3.4 * k), (y1 - 19 * k, 0.8 * k)]
    r.poly(band(pot, x), "$gold")


def draw_professional(r, J, P):
    hw, rw, hb, ht = P["hall"]
    gw, gh, rise = P["door"]
    top = P["steps"][-1][1]
    mf, mn, my = P["main"]
    lf, ln, ly = P["low"]
    py, pw = P["pole"]
    part(r, J, "prop")
    fl, fh = P["flag"]
    r.poly([[0, py + 2], [fl * 0.5, py + 2 + fh * 0.2], [fl, py + 2 + fh * 0.5], [fl * 0.45, py + 2 + fh * 0.72],
            [0, py + 2 + fh]], "$flag")
    r.poly([[0, py + 2 + fh * 0.64], [fl - 5, py + 2 + fh * 0.52], [fl * 0.45, py + 2 + fh * 0.72], [0, py + 2 + fh]],
           "$flag.shade", stroke="none")
    part(r, J, "body")
    r.rect(-pw, py - 1, 2 * pw, my - 14 - py, "$gold")
    for s in (-1, 1):
        spire_pro(r, s * P["side"], lf, ln, ht + 2, ly, 0.7, 2)
    spire_pro(r, 0, mf, mn, ht + 2, my, 1, 4)
    for s in (-1, 1):
        prof = curve(9, 3, ht + 2, ht - 34, 0.1, per=4)
        x = s * (mf - 5)
        r.poly(band(prof, x), "$stone")
        r.poly([[x + w, y] for y, w in prof] + [[x + w * 0.3, y] for y, w in reversed(prof)], "$stone.shade",
               stroke="none")
        r.poly(band([(ht - 33, 4), (ht - 37, 4.5), (ht - 40, 2), (ht - 44, 0.8)], x), "$gold")
    r.poly(arch(0, ht + 1, 9.5, 11, 9), "$wall")
    r.poly(arch(0, ht + 1, 6, 10, 6), "$niche", stroke="none")
    r.rect(-hw, hb - 2, 2 * hw, top - hb + 4, "$wall")
    r.rect(-hw, hb, 2 * hw, 4, "$wall.shade", stroke="none")
    for x in (-37, 37):
        r.poly(arch(x, top, 8, 17, 7), "$niche")
    r.poly([[-rw, hb], [-rw + 2, hb - 4], [-rw + 5, ht], [rw - 5, ht], [rw - 2, hb - 4], [rw, hb]], "$stone")
    r.rect(-rw + 1, hb - 2.8, 2 * rw - 2, 2.8, "$stone.shade", stroke="none")
    r.rect(-rw + 7, ht + 1.5, 46, 2.6, "$stone.light", stroke="none")
    for x in (-57, -20, 20, 57):
        r.poly([[x - 6, hb], [x + 6, hb], [x + 3.4, hb + 5], [x + 3.4, top - 4], [x + 5, top - 4], [x + 5, top],
                [x - 5, top], [x - 5, top - 4], [x - 3.4, top - 4], [x - 3.4, hb + 5]], "$stone")
        r.rect(x + 0.7, hb + 5, 2.7, top - hb - 9, "$stone.shade", stroke="none")
    r.poly(arch(0, top, gw + 2.6, gh, rise + 2), "$stone")
    r.poly(arch(0, top, gw, gh, rise), "$niche", stroke="none")
    for w, y in reversed(P["steps"]):
        r.rect(-w, y, 2 * w, -y, "$stone")
        r.rect(-w + 0.6, y + 4.4, 2 * w - 1.2, 2.6, "$stone.shade", stroke="none")
    st = P["stair"]
    for i in range(3):
        y = top + 7 * i
        r.rect(-st - 1.5 * i, y, 2 * st + 3 * i, 7, "$wall", stroke="none")
        r.rect(-st - 1.5 * i, y + 4.4, 2 * st + 3 * i, 2.6, "$wall.shade", stroke="none")
    for s in (-1, 1):
        r.poly([[s * st, top - 3], [s * (st + 5), top - 3], [s * (st + 9), 0], [s * (st + 3), 0]], "$stone")
    for s, gw, gh, y0 in leaves(r, J, P):
        r.rect(min(0, s * gw), y0, gw, gh, "$wood")
        for y in (y0 + 2.6, y0 + gh / 2 + 1.4):
            r.rect(s * gw / 2 - gw / 2 + 2.4, y, gw - 4.8, gh / 2 - 5, "$wood.shade", stroke="none")
        r.circle(s * 1.9, y0 + gh * 0.5, 1.4, "$gold", stroke="none")


COLOURS = {
    "rounded": {"stone": "#ff8f33", "wall": "#fff3dc", "gold": "#ffd23f", "flag": "#e8443a", "wood": "#a85a2e",
                "niche": "#7a3b22", "line": "#5a2a0c"},
    "simple": {"stone": "#ff9a3e", "wall": "#fff3dc", "gold": "#ffd23f", "flag": "#e8443a", "wood": "#a85a2e",
               "niche": "#7a3b22", "line": "#964a12"},
    "professional": {"stone": "#d98d52", "wall": "#f8efdc", "band": "#b56a38", "gold": "#e2b843", "flag": "#c94a3f",
                     "wood": "#8a5233", "niche": "#5a3426", "line": "#5a3216"},
}
LIGHTS = {"rounded": {"niche": "#ffc62e"}, "simple": {"niche": "#ffc62e"}, "professional": {"niche": "#ecb93a"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump beehive spires with bun discs on a soft hall",
        "simple": "faceted spires with straight cream bands, one straight-chord shade each",
        "professional": "slim ribbed spires with small spires on their shoulders, bracketed pillars, panelled doors"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hindu temple", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "deck")
    r.view("side", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": 0.2}, "door_r": {"scale_x": 0.2}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} Hindu temple (mandir), front: {LOOK[style]}; a tall curved orange "
                             "sandstone spire between two lower ones, golden discs and pot finials, a red pennant on "
                             "top (part prop, turns at its pole), a cream hall with pillars and arched niches on a stepped plinth "
                             "with a stair; double doors (states closed / open); variant lights on (warm niches); "
                             "part deck = the plinth's top, where people stand.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "hindu_temple"),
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
        sheet.save(os.path.join(a.out, f"hindu_temple-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
