#!/usr/bin/env python3
"""Mosque in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: prayer hall, on y 0), minaret_l / minaret_r, dome (drum, dome, crescent), front (the tall
  entrance front with its pointed arch), door_l / door_r (hinged on the jambs of the arch);
- ``PROPS``: proportions per style (widths, levels, dome and arch sizes);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/mosque.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/mosque.py --style simple --save

A sand prayer hall with white trim under one big green dome with a golden crescent, a minaret at each end, a tall entrance front with
a pointed arch and double doors under a fan light, pointed windows either side.
Rounded = a fat bulb dome, stubby pill minarets with bulb caps; simple = a faceted dome, tapered cut-card minarets with
straight cone caps, one straight shade cut each; professional = a slender onion dome on a windowed drum, tall minarets
with two balconies and a lantern, small side domes.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, even, shade_split, soft, spline  # noqa: E402

META = dict(id="mosque", name="mosque", emoji="1F54C", group="travel_places", subgroup="place-religious",
            tags=["mosque", "islam", "muslim", "religion", "worship", "prayer", "minaret", "dome", "building"],
            kind="place", template="object_rigid", drawn="side", main="wall", tier=3,
            aliases=["masjid"])
REAL_H = 3000

SKELETON = {"minaret_l": ("body", 1), "minaret_r": ("body", 1), "dome": ("body", -1), "body": (None, 0),
            "front": ("body", 2), "door_l": ("front", 3), "door_r": ("front", 3)}

# w / top: hall half width and roof line, mx / mw / mt: minaret centre, half width, shaft top, dr / dy / dh: dome half
# width, foot and height, fw / ft: entrance front, aw / ah: arch half width and height, dw: door leaf width
PROPS = {
    "rounded": {"w": 86, "top": -56, "mx": 88, "mw": 12, "mt": -100, "dr": 45, "dy": -64, "dh": 68,
                "fw": 32, "ft": -70, "aw": 17, "ah": 52},
    "simple": {"w": 86, "top": -54, "mx": 88, "mw": 11, "mt": -104, "dr": 43, "dy": -66, "dh": 58,
               "fw": 31, "ft": -70, "aw": 17, "ah": 53},
    "professional": {"w": 88, "top": -44, "mx": 92, "mw": 6.5, "mt": -122, "dr": 35, "dy": -66, "dh": 56,
                     "fw": 25, "ft": -58, "aw": 13, "ah": 43},
}

JAMB = 0.56


def joints(P):
    return {"body": (0, 0), "minaret_l": (-P["mx"], 0), "minaret_r": (P["mx"], 0), "dome": (0, P["dy"]),
            "front": (0, 0), "door_l": (-P["aw"], 0), "door_r": (P["aw"], 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def mirror(right):
    """A closed outline from its right half, listed bottom to top (a point on the axis is not doubled)."""
    return list(right) + [(-x, y) for x, y in reversed(right) if abs(x) > 0.01]


def at(pts, x, y=0):
    return [(px + x, py + y) for px, py in pts]


def arch(a, base, h, n=7):
    """A pointed arch: straight jambs to JAMB of the height, then two arcs that meet in a point."""
    spring, rise = base - h * JAMB, h * (1 - JAMB)
    R = (a * a + rise * rise) / (2 * a)
    end = math.asin(min(1.0, rise / R))
    return mirror([(a, base)] + [(a - R + R * math.cos(end * i / n), spring - R * math.sin(end * i / n))
                                 for i in range(n)] + [(0, base - h)])


def bulb(R, h, foot=0.8, per=6):
    """A smooth onion dome on y 0: narrow foot, belly at a third, drawn in to a tip."""
    half = spline([(R * foot, 0), (R, -h * 0.28), (R * 0.86, -h * 0.56), (R * 0.42, -h * 0.8), (R * 0.12, -h * 0.93),
                   (0, -h)], per=per, closed=False)
    return mirror(half)


def moon(x, y, R, gap=52, n=12):
    """A crescent centred on (x, y), its horns up and to the right."""
    turn, open_ = math.radians(-50), math.radians(gap)
    outer = [(math.cos(turn + open_ + (2 * math.pi - 2 * open_) * i / n),
              math.sin(turn + open_ + (2 * math.pi - 2 * open_) * i / n)) for i in range(n + 1)]
    dx, dy = 0.42 * math.cos(turn), 0.42 * math.sin(turn)
    k = math.hypot(outer[0][0] - dx, outer[0][1] - dy)
    a0 = math.atan2(outer[0][1] - dy, outer[0][0] - dx)
    a1 = math.atan2(outer[-1][1] - dy, outer[-1][0] - dx)
    if a1 < a0:
        a1 += 2 * math.pi
    inner = [(dx + k * math.cos(a1 + (a0 - a1) * i / n), dy + k * math.sin(a1 + (a0 - a1) * i / n))
             for i in range(1, n)]
    return [(x + R * px, y + R * py) for px, py in outer + inner]


def leaf(P, side):
    """A door leaf: from the jamb to the centre line, up to where the arch springs (the fan above it stays put)."""
    return rect(min(0, side * P["aw"]), -P["ah"] * JAMB, max(0, side * P["aw"]), 0)


def draw_rounded(r, J, P):
    w, top, mx, mw, mt, dr, dy, dh, fw, ft, aw, ah = P.values()
    for s, pid in ((-1, "minaret_l"), (1, "minaret_r")):
        part(r, J, pid)
        x = s * mx
        r.rrect(x - mw, mt, mw * 2, -mt, 6, "$wall")
        r.poly(even(at(bulb(mw + 2, 34, 0.75), x, mt), 3), "$dome", smooth=True)
        r.circle(x, mt - 35, 5, "$gold")
        r.rrect(x - mw - 6, mt - 3, mw * 2 + 12, 12, 6, "$wall")
        r.rrect(x - mw - 3, mt + 4, mw * 2 + 6, 4, 2, "$wall.shade", stroke="none")
        r.poly(soft(at(arch(4.2, 0, 17), x, mt + 34), 2, 20), "$glass", smooth=True, stroke="none")
    part(r, J, "dome")
    r.poly(even(at(bulb(dr, dh, 0.84), 0, dy), 4), "$dome", smooth=True)
    r.poly(crescent(0, dy - dh * 0.32, dr - 4, dh * 0.4, -20, 80, 10), "$dome.shade", smooth=True, stroke="none")
    r.rrect(-3, dy - dh - 8, 6, 14, 3, "$gold")
    r.poly(soft(moon(0, dy - dh - 19, 14, 62), 2, 40), "$gold", smooth=True)
    part(r, J, "body")
    r.rrect(-w, top, w * 2, -top, 9, "$side")
    r.rrect(-w + 4, -10, w * 2 - 8, 7, 3, "$side.shade", stroke="none")
    for x in (-54, 54):
        r.poly(soft(at(arch(9, 0, 30), x, -15), 3, 28), "$glass", smooth=True, stroke="none")
    r.rrect(-40, dy - 5, 80, 14, 7, "$wall")
    part(r, J, "front")
    r.rrect(-fw, ft, fw * 2, -ft, 9, "$wall")
    r.poly(soft(arch(aw + 6, 0, ah + 8), [1, 1] + [3] * 13, 48), "$dome", stroke="none")
    r.poly(arch(aw, 0, ah), "$hall", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.poly(leaf(P, s), "$door", stroke="none")
        r.rrect(s * 8.5 - 3, -23, 6, 17, 3, "$door.shade", stroke="none")


def draw_simple(r, J, P):
    w, top, mx, mw, mt, dr, dy, dh, fw, ft, aw, ah = P.values()

    def cut(pts, fill, a, b, least=5):
        """A block with its lower right cut off in the shade tone by the line a -> b."""
        r.poly(pts, fill)
        dark = shade_split(pts, a, b, least)[1]
        if dark:
            r.poly(dark, f"{fill}.shade", stroke="none")

    for s, pid in ((-1, "minaret_l"), (1, "minaret_r")):
        part(r, J, pid)
        x = s * mx
        cut([(x - mw + 2, mt), (x + mw - 2, mt), (x + mw, 0), (x - mw, 0)], "$wall", (x + 1, 0), (x + mw - 2, mt + 14))
        cut([(x - mw - 1, mt), (x, mt - 34), (x + mw + 1, mt)], "$dome", (x + 2, mt), (x + 4, mt - 26))
        r.poly([(x, mt - 42), (x + 4.5, mt - 36), (x, mt - 28), (x - 4.5, mt - 36)], "$gold")
        r.poly([(x - mw - 6, mt - 3), (x + mw + 6, mt - 3), (x + mw + 4, mt + 5), (x + mw - 2, mt + 10),
                (x - mw + 2, mt + 10), (x - mw - 4, mt + 5)], "$wall")
        r.poly(at(arch(4, 0, 17, 1), x, mt + 34), "$glass", stroke="none")
    part(r, J, "dome")
    pts = at(mirror([(dr * 0.86, 0), (dr, -dh * 0.26), (dr * 0.9, -dh * 0.55), (dr * 0.52, -dh * 0.84), (0, -dh)]),
             0, dy)
    cut(pts, "$dome", (dr * 0.22, dy), (dr * 0.78, dy - dh * 0.72))
    r.poly(rect(-2.8, dy - dh - 8, 2.8, dy - dh + 5), "$gold")
    r.poly(moon(0, dy - dh - 18, 12, 60, 8), "$gold")
    part(r, J, "body")
    cut(rect(-w, top, w, 0), "$side", (w - 40, 0), (w, top + 16))
    r.poly(rect(-w - 3, top - 3, w + 3, top + 4), "$wall")
    for x in (-53, 53):
        r.poly(at(arch(8.5, 0, 30, 2), x, -13), "$glass", stroke="none")
    r.poly(rect(-40, dy - 4, 40, dy + 14), "$wall")
    part(r, J, "front")
    cut(rect(-fw, ft, fw, 0), "$wall", (fw - 8, 0), (fw - 1, ft))
    r.poly(arch(aw + 5, 0, ah + 8, 2), "$dome", stroke="none")
    r.poly(arch(aw, 0, ah, 2), "$hall", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.poly(leaf(P, s), "$door" if s < 0 else "$door.shade", stroke="none")
        r.poly(rect(s * 5 - 2.7, -17, s * 5 + 2.7, -11), "$gold", stroke="none")


def draw_professional(r, J, P):
    w, top, mx, mw, mt, dr, dy, dh, fw, ft, aw, ah = P.values()
    for s, pid in ((-1, "minaret_l"), (1, "minaret_r")):
        part(r, J, pid)
        x = s * mx
        r.poly([(x - mw, mt), (x + mw, mt), (x + mw + 1.5, 0), (x - mw - 1.5, 0)], "$wall")
        r.poly([(x + mw * 0.3, mt), (x + mw - 0.4, mt), (x + mw + 1, -0.5), (x + mw * 0.36, -0.5)], "$wall.shade",
               stroke="none")
        r.poly(rect(x - 4.6, mt - 15, x + 4.6, mt), "$wall")
        r.poly(at(arch(2.2, 0, 11), x, mt - 2), "$glass", stroke="none")
        r.poly(at(bulb(6.4, 21, 0.78), x, mt - 15), "$dome")
        r.poly(rect(x - 1.4, mt - 44, x + 1.4, mt - 33), "$gold")
        r.circle(x, mt - 41, 2.8, "$gold")
        for y in (mt, mt + 46):
            r.poly([(x - mw - 4, y - 5), (x + mw + 4, y - 5), (x + mw + 4, y), (x + mw, y + 5), (x - mw, y + 5),
                    (x - mw - 4, y)], "$wall")
    part(r, J, "dome")
    r.poly(at(bulb(dr, dh, 0.82, 8), 0, dy), "$dome")
    r.poly(at(spline([(dr * 0.8, -1), (dr * 0.97, -dh * 0.28), (dr * 0.83, -dh * 0.56), (dr * 0.4, -dh * 0.79)], 6, False)
              + spline([(dr * 0.4, -dh * 0.79), (dr * 0.58, -dh * 0.5), (dr * 0.62, -dh * 0.25), (dr * 0.46, -1)], 6, False)[1:],
              0, dy), "$dome.shade", stroke="none")
    r.poly(at(spline([(-dr * 0.82, -dh * 0.24), (-dr * 0.74, -dh * 0.5), (-dr * 0.42, -dh * 0.72)], 6, False)
              + spline([(-dr * 0.42, -dh * 0.72), (-dr * 0.6, -dh * 0.48), (-dr * 0.68, -dh * 0.24)], 6, False)[1:], 0, dy),
           "$dome.light", stroke="none")
    r.poly(rect(-1.4, dy - dh - 9, 1.4, dy - dh + 3), "$gold")
    r.poly(moon(0, dy - dh - 14, 7), "$gold")
    r.poly(rect(-dr * 0.88, dy - 2, dr * 0.88, top + 2), "$wall")
    r.poly(rect(dr * 0.5, dy - 1.4, dr * 0.88 - 0.5, top + 2), "$wall.shade", stroke="none")
    part(r, J, "body")
    for x in (-58, 58):
        r.poly(at(bulb(14, 21, 0.86), x, top), "$dome")
        r.poly(rect(x - 1.4, top - 28, x + 1.4, top - 19), "$gold")
    r.poly(rect(-w, top, w, 0), "$side")
    r.poly(rect(-w + 0.5, -5, w - 0.5, -0.5), "$side.shade", stroke="none")
    r.poly(rect(-w - 2, top - 2, w + 2, top + 3), "$wall")
    for x in (-68, -48, 48, 68):
        r.poly(at(arch(5.5, 0, 24), x, -10), "$glass")
    part(r, J, "front")
    r.poly(rect(-fw, ft, fw, 0), "$wall")
    r.poly(rect(fw - 4, ft + 1, fw - 0.5, -0.5), "$wall.shade", stroke="none")
    r.poly(rect(-fw - 2, ft - 3, fw + 2, ft + 2), "$wall")
    r.poly(arch(aw + 4, 0, ah + 6), "$dome")
    r.poly(arch(aw, 0, ah), "$hall", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.poly(leaf(P, s), "$door")
        for y0, y1 in ((-21, -13), (-10, -3)):
            r.poly(rect(s * aw / 2 - 3.4, y0, s * aw / 2 + 3.4, y1), "$door.shade", stroke="none")


COLOURS = {
    "rounded": {"wall": "#fff3dc", "wall_shade": "#ecd3a4", "side": "#ffdc9a", "dome": "#35c07a", "gold": "#ffc52e", "door": "#b5672e", "hall": "#38507c",
                "glass": "#4b7fd0", "line": "#5a4214"},
    "simple": {"wall": "#fbeed3", "wall_shade": "#dcc597", "side": "#f0d39a", "dome": "#41b56c", "gold": "#f5bd33", "door": "#a5622f", "hall": "#3c4f73",
               "glass": "#4f7cc0", "line": "#86682f"},
    "professional": {"wall": "#f3ead8", "wall_shade": "#cdbd9c", "side": "#dfcfae", "dome": "#4a9276", "gold": "#d9ab3e", "door": "#855335", "hall": "#36404f",
                     "glass": "#4a658c", "line": "#5f5030"},
}
LIGHTS = {"rounded": {"hall": "#ffd84a", "glass": "#ffc02e"}, "simple": {"hall": "#ffd65a", "glass": "#f7b733"},
          "professional": {"hall": "#f3d488", "glass": "#e8b550"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat bulb dome, stubby minarets with bulb caps",
        "simple": "a faceted dome, tapered cut-card minarets with cone caps, straight shade cuts",
        "professional": "an onion dome on a drum, small side domes, slender minarets with two balconies"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Mosque", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": 0.2}, "door_r": {"scale_x": 0.2}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} mosque, front ({LOOK[style]}): sand prayer hall with white front, big green dome "
                             "with a golden crescent, two minarets, a pointed entrance arch with brown double doors; "
                             "large scenery; states closed / open (the doors), variant lights on (windows and hall "
                             "lit warm).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "mosque"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mosque-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
