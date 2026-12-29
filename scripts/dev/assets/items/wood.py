#!/usr/bin/env python3
"""Wood (a sawn log) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the log, its sawn end laid on) + branch (a sawn-off side branch on top) + half (the
  second split half, drawn only in the split state), the same in every style;
- ``PROPS``: proportions per style (length, radius, end ellipse, branch);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states whole / split.

    python scripts/dev/assets/items/wood.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wood.py --style simple --save

Side view of a log lying on the ground, its sawn end turned to the right. Rounded = a chunky pill of a log with a big
round end and one ring; simple = a straight-sided block with a faceted end and chord shades; professional = a longer
log at real ratios with a bark rim, three growth rings, a drying crack and bark furrows.

Rig coords: y down, ground at y 0, x 0 under the log's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, shade_split, soft  # noqa: E402

META = dict(id="wood", name="wood", emoji="1FAB5", group="travel_places", subgroup="place-building",
            tags=["wood", "log", "timber", "lumber", "firewood", "tree", "forest", "campfire"],
            kind="prop", template="object_rigid", drawn="side", main="bark", tier=2,
            aliases=["log", "firewood", "timber", "lumber", "split wood"])
REAL_W_CM = 50

SKELETON = {"body": (None, 0, "body"), "branch": ("body", -1, None), "half": ("body", 1, None)}

# size = (length, radius); end = half width of the sawn end's ellipse; branch = (x on the log, lean x, rise, half
# width); half = (length, height, tilt degrees, x of its low corner) of the leaning split half
PROPS = {
    "rounded": {"size": (190, 50), "end": 31, "branch": (-34, -20, 30, 15), "half": (150, 46, 20, -138)},
    "simple": {"size": (196, 47), "end": 27, "branch": (-36, -18, 28, 13), "half": (156, 44, 19, -142)},
    "professional": {"size": (212, 45), "end": 21, "branch": (-44, -17, 25, 10), "half": (170, 40, 17, -156)},
}


def joints(P):
    _length, rad = P["size"]
    bx = P["branch"][0]
    return {"body": (0, -rad), "branch": (bx, -2 * rad + 12), "half": (P["half"][3], 0)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arc(cx, cy, rx, ry, a0, a1, n):
    """n + 1 points on an ellipse from a0 to a1 degrees (0 = right, 90 = down)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def log(P, far, n):
    """The log's outline: straight top and bottom, the sawn end's ellipse on the right, the far end's on the left."""
    length, rad = P["size"]
    e = P["end"]
    return arc(length / 2 - e, -rad, e, rad, -90, 90, n) + arc(-length / 2 + far, -rad, far, rad, 90, 270, n)


def dome(P, far, n):
    """A split half lying on its flat face: the upper half of the log's outline."""
    length, rad = P["size"]
    e = P["end"]
    return arc(length / 2 - e, 0, e, rad, -90, 0, n) + arc(-length / 2 + far, 0, far, rad, 180, 270, n)


def tilted(P, pts):
    """Points of the leaning half, given level with its low corner at (0, 0) -> leaning up to the right."""
    a = -math.radians(P["half"][2])
    x0 = P["half"][3]
    return [(x0 + x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)) for x, y in pts]


def stub(P):
    """The side branch: (its four corners, its sawn tip's centre, its tilt in degrees)."""
    x, lean, rise, hw = P["branch"]
    top = -2 * P["size"][1]
    size = math.hypot(lean, rise + 14)
    nx, ny = (rise + 14) / size, lean / size
    tip = (x + lean, top - rise)
    foot = (x, top + 14)
    corners = [(foot[0] - nx * hw * 1.25, foot[1] - ny * hw * 1.25), (tip[0] - nx * hw, tip[1] - ny * hw),
               (tip[0] + nx * hw, tip[1] + ny * hw), (foot[0] + nx * hw * 1.25, foot[1] + ny * hw * 1.25)]
    return corners, tip, math.degrees(math.atan2(ny, nx))


def under_half(r, P, hull, drop):
    """The leaning half's shadow on the lying one (they are the same bark, so it also parts them)."""
    w, h = P["half"][:2]
    r.poly(clip(hull, tilted(P, box(0, -h, w + drop * 0.6, drop))), "$bark.shade", stroke="none")


def turned(pts, at, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in pts]


def draw_rounded(r, J, P):
    length, rad = P["size"]
    e = P["end"]
    cx = length / 2 - e
    part(r, J, "body")
    hull = even(log(P, 40, 22), 6)
    r.poly(hull, "$bark", smooth=True)
    r.poly(clip(hull, box(-length, -rad * 0.52, length, 4)), "$bark.shade", stroke="none")
    r.capsule((-52, -rad * 1.42), (-8, -rad * 1.42), 4, 4, fill="$bark.shade", stroke="none")
    r.capsule((-22, -rad * 0.95), (24, -rad * 0.95), 4, 4, fill="$bark.shade", stroke="none")
    r.ellipse(cx, -rad, e - 5, rad - 6, "$cut", stroke="none")
    r.ellipse(cx, -rad, e - 12, rad - 17, "$ring", stroke="none")
    r.ellipse(cx, -rad, e - 18, rad - 26, "$cut", stroke="none")
    r.draw("split")
    hull = soft(dome(P, 34, 12), 9, 44)
    r.poly(hull, "$bark", smooth=True)
    under_half(r, P, hull, 11)
    window = box(-length, -rad * 2, length, -5)
    for k, fill in ((0.86, "$cut"), (0.6, "$ring"), (0.36, "$cut")):
        r.poly(clip(arc(cx, -2, (e - 1) * k, rad * k, -180, 0, 18), window), fill, stroke="none")
    r.draw()
    part(r, J, "branch")
    corners, tip, deg = stub(P)
    hw = P["branch"][3]
    r.poly(soft(corners, 6, 36), "$bark", smooth=True)
    r.poly(turned(arc(0, 7.5, hw - 5, 5, 0, 345, 23), tip, deg), "$cut", stroke="none")
    r.draw("split")
    r.draw()
    part(r, J, "half")
    r.draw("split")
    w, h = P["half"][:2]
    r.poly(tilted(P, soft(box(0, -h, w, 0), 15, 44)), "$bark", smooth=True)
    r.poly(tilted(P, soft(box(5, -h + 5, w - 5, -14), 11, 40)), "$cut", smooth=True, stroke="none")
    for x0, x1, y in ((22, 82, -h + 14), (62, 126, -h + 23)):
        a, b = tilted(P, [(x0, y), (x1, y)])
        r.capsule(a, b, 2.6, 2.6, fill="$ring", stroke="none")
    r.draw()


def draw_simple(r, J, P):
    length, rad = P["size"]
    e = P["end"]
    cx = length / 2 - e
    part(r, J, "body")
    hull = arc(cx, -rad, e, rad, -90, 90, 5) + arc(-length / 2 + 13, -rad, 13, rad, 90, 270, 3)
    r.poly(hull, "$bark")
    _, dark = shade_split(hull, (-length, -rad * 0.34), (length, -rad * 0.72))
    r.poly(dark, "$bark.shade", stroke="none")
    r.poly([(-66, -rad * 1.5), (-12, -rad * 1.5), (-18, -rad * 1.32), (-60, -rad * 1.32)], "$bark.shade",
           stroke="none")
    r.poly([(-24, -rad * 1.02), (34, -rad * 1.02), (28, -rad * 0.84), (-18, -rad * 0.84)], "$bark.shade",
           stroke="none")
    face = arc(cx, -rad, e - 4, rad - 5, -90, 234, 9)
    r.poly(face, "$cut", stroke="none")
    _, dark = shade_split(face, (cx - e, -rad * 0.2), (cx + e, -rad * 1.05))
    r.poly(dark, "$cut.shade", stroke="none")
    r.poly(arc(cx, -rad, e - 11, rad - 18, -90, 234, 9), "$ring", stroke="none")
    r.poly(arc(cx, -rad, e - 17, rad - 28, -90, 234, 9), "$cut", stroke="none")
    r.draw("split")
    r.poly(dome(P, 13, 3), "$bark")
    _, dark = shade_split(dome(P, 13, 3), (-length, -rad * 0.2), (length, -rad * 0.42))
    r.poly(dark, "$bark.shade", stroke="none")
    under_half(r, P, dome(P, 13, 3), 10)
    for k, fill in ((0.84, "$cut"), (0.58, "$ring"), (0.34, "$cut")):
        r.poly([(x, y - 4) for x, y in arc(cx, 0, e * k, rad * k, -180, 0, 5)], fill, stroke="none")
    r.draw()
    part(r, J, "branch")
    corners, tip, deg = stub(P)
    hw = P["branch"][3]
    r.poly(corners, "$bark")
    r.poly(turned([(-hw + 3, 3), (hw - 3, 3), (hw - 3, 9), (-hw + 3, 9)], tip, deg), "$cut", stroke="none")
    r.draw("split")
    r.draw()
    part(r, J, "half")
    r.draw("split")
    w, h = P["half"][:2]
    r.poly(tilted(P, [(3, -h), (w - 3, -h), (w, -h + 3), (w, -9), (w - 9, 0), (9, 0), (0, -9), (0, -h + 3)]), "$bark")
    face = [(4, -h + 4), (w - 4, -h + 4), (w - 4, -13), (4, -13)]
    r.poly(tilted(P, face), "$cut", stroke="none")
    _, dark = shade_split(tilted(P, face), tilted(P, [(0, -10)])[0], tilted(P, [(w, -h * 0.62)])[0])
    r.poly(dark, "$cut.shade", stroke="none")
    for x0, x1, y in ((16, 74, -h + 11), (54, 112, -h + 20)):
        r.poly(tilted(P, box(x0, y, x1, y + 4.5)), "$ring", stroke="none")
    r.draw()


def furrow(r, x0, x1, y, w):
    """A bark furrow: a slim lens in the shade tone."""
    r.poly([(x0, y), (x0 + (x1 - x0) * 0.3, y - w), (x1, y + w * 0.3), (x0 + (x1 - x0) * 0.6, y + w)], "$bark.shade",
           stroke="none")


def draw_professional(r, J, P):
    length, rad = P["size"]
    e = P["end"]
    cx = length / 2 - e
    part(r, J, "body")
    hull = log(P, 15, 18)
    r.poly(hull, "$bark")
    r.poly(clip(hull, box(-length, -rad * 0.46, length, 4)), "$bark.shade", stroke="none")
    r.poly([(-26, -rad * 1.77), (2, -rad * 1.81), (50, -rad * 1.77), (2, -rad * 1.73)], "$bark.light", stroke="none")
    for x0, x1, y in ((-84, -40, -1.42), (-22, 34, -1.46), (-64, -8, -1.1), (6, 52, -1.06), (-88, -52, -0.76),
                      (-34, 22, -0.74)):
        furrow(r, x0, x1, rad * y, 1.9)
    r.ellipse(cx, -rad, e - 3.2, rad - 4.5, "$cut")
    for k, fill in ((0.76, "$ring"), (0.69, "$cut"), (0.49, "$ring"), (0.41, "$cut"), (0.17, "$ring")):
        r.ellipse(cx, -rad, (e - 3) * k, (rad - 4) * k, fill, stroke="none")
    r.poly([(cx + 1, -rad - 3), (cx + 9.5, -rad * 1.72), (cx + 12, -rad * 1.64)], "$ring", stroke="none")
    r.draw("split")
    r.poly(dome(P, 15, 14), "$bark")
    r.poly(clip(dome(P, 15, 14), box(-length, -rad * 0.26, length, 4)), "$bark.shade", stroke="none")
    under_half(r, P, dome(P, 15, 14), 7)
    for x0, x1, y in ((10, 60, -0.72), (-10, 44, -0.44)):
        furrow(r, x0, x1, rad * y, 1.8)
    r.poly([(x, y - 1.5) for x, y in arc(cx, 0, e * 0.86, rad * 0.88, -180, 0, 18)], "$cut")
    for k, fill in ((0.66, "$ring"), (0.58, "$cut"), (0.38, "$ring"), (0.29, "$cut")):
        r.poly([(x, y - 2.5) for x, y in arc(cx, 0, e * k, rad * k, -180, 0, 16)], fill, stroke="none")
    r.draw()
    part(r, J, "branch")
    corners, tip, deg = stub(P)
    hw = P["branch"][3]
    r.poly(corners, "$bark")
    r.poly([corners[3], corners[2], ((corners[1][0] + corners[2][0] * 2) / 3, (corners[1][1] + corners[2][1] * 2) / 3),
            ((corners[0][0] + corners[3][0] * 2) / 3, (corners[0][1] + corners[3][1] * 2) / 3)], "$bark.shade",
           stroke="none")
    r.poly(turned(arc(0, 0, hw, 4, 0, 345, 23), tip, deg), "$cut")
    r.draw("split")
    r.draw()
    part(r, J, "half")
    r.draw("split")
    w, h = P["half"][:2]
    r.poly(tilted(P, soft(box(0, -h, w, 0), [2, 2, 8, 8], 60)), "$bark")
    r.poly(tilted(P, box(1.5, -h + 1.5, w - 1.5, -9)), "$cut")
    r.poly(tilted(P, box(3, -13, w - 3, -10)), "$cut.shade", stroke="none")
    for x0, x1, y in ((10, 92, -h + 8), (60, 158, -h + 14), (14, 74, -h + 20)):
        r.poly(tilted(P, [(x0, y), ((x0 + x1) / 2, y - 1.2), (x1, y), ((x0 + x1) / 2, y + 1.2)]), "$ring",
               stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"bark": "#c4763a", "cut": "#ffdf9e", "ring": "#f0a850", "line": "#4a2a10"},
    "simple": {"bark": "#b8743a", "cut": "#ffdca0", "ring": "#e0a05a", "line": "#6e4420"},
    "professional": {"bark": "#8f5f40", "cut": "#e6c79a", "ring": "#c2935e", "line": "#4e2f1a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky pill of a log with a big round end and one growth ring",
        "simple": "a straight-sided log with a faceted end and straight-chord shades",
        "professional": "a longer log at real ratios with a bark rim, fine growth rings, a drying crack and bark "
                        "furrows"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Wood", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": round((y1 - y0) * REAL_W_CM / (x1 - x0), 1), "w": REAL_W_CM})
    r.state("whole", {"body": {"swap": "plain"}, "branch": {"swap": "plain"}, "half": {"swap": "plain"}})
    r.state("split", {"body": {"swap": "split"}, "branch": {"swap": "split"}, "half": {"swap": "split"}})
    r.data["description"] = (
        f"{style.capitalize()} log of wood lying on the ground, brown bark, its pale sawn end with growth rings to "
        f"the right and a sawn-off branch on top: {LOOK[style]}. States: whole (rest) and split (chopped into two "
        "halves, one leaning on the other with its pale inside showing: firewood). For a woodpile place several.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3", "wood"),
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
        sheet.save(os.path.join(a.out, f"wood-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
