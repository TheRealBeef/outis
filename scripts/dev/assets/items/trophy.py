#!/usr/bin/env python3
"""Trophy in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: cup, handles, stem, foot) and base (the plinth, another material: own part, no std);
- ``PROPS``: proportions per style (cup width / depth, handle reach / grip, stem, foot, plinth);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the silver / bronze colour variants.

    python scripts/dev/assets/items/trophy.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/trophy.py --style simple --save

Styles differ by shape language: rounded = a soft half-egg cup with fat ring handles, a pill stem with a round
knob, a soft plinth, one soft shade band down the right wall, no gloss; simple = a faceted cup with squared handles,
hexagon knob, straight plinth, straight-chord shades; professional = a real-ratio tulip cup with slim handles,
a stepped foot, a slim plinth with a plaque, hard shade + white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="trophy", name="trophy", emoji="1F3C6", group="activities", subgroup="award-medal",
            tags=["trophy", "cup", "award", "prize", "winner", "gold", "champion"], kind="object",
            template="object_rigid", drawn="side", main="gold", tier=1, aliases=["trophy cup", "award cup"])

SKELETON = {"body": (None, 0, "body"), "base": ("body", -1, None)}

PROPS = {
    "rounded": {"rim": -142, "t": 42, "d": 72, "hr": 33, "hg": 11, "hy": 0.36, "hry": 24,
                "stem": (7, -72, -34), "knob": (-52, 11, 7), "foot": (-36, 17, 26), "plinth": (24, 33),
                "size": {"h": 32, "w": 29}},
    "simple": {"rim": -142, "t": 40, "d": 70, "hr": 27, "hg": 9, "hy": 0.34, "hry": 19,
               "stem": (6, -72, -34), "knob": (-53, 10, 7), "foot": (-36, 15, 25), "plinth": (24, 32),
               "size": {"h": 32, "w": 25}},
    "professional": {"rim": -150, "t": 34, "d": 66, "hr": 24, "hg": 6, "hy": 0.3, "hry": 21,
                     "stem": (4, -84, -34), "knob": (-60, 8, 5), "foot": (-34, 9, 21), "plinth": (24, 27),
                     "size": {"h": 34, "w": 24}},
}


def joints(P):
    return {"body": (0, P["rim"] / 2), "base": (0, -P["plinth"][0] / 2)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(pts):
    return [(-x, y) for x, y in pts]


def cup_side(P, s, k=2.0):
    """Cup half width at depth share s (0 = rim, 1 = bottom): a bowl that narrows to the stem."""
    t, w0 = P["t"], P["stem"][0] + 3
    return w0 + (t - w0) * max(0.0, 1 - s ** k) ** 0.5


def cup_pts(P, n=14, k=2.0):
    rim, d = P["rim"], P["d"]
    right = [(cup_side(P, i / n, k), rim + d * i / n) for i in range(n + 1)]
    return right + mirror(right[::-1])


def handle_pts(P, k=2.0, round_=True, ch=7):
    """Right handle: a closed C (outer then inner arc) whose ends tuck into the cup wall, so no closing edge."""
    rim, d, reach, g, ry = P["rim"], P["d"], P["hr"], P["hg"], P["hry"]
    cy = rim + d * P["hy"]
    y_top, y_bot = cy - ry, cy + ry
    wall_bot = cup_side(P, (y_bot - rim) / d, k)
    cx = cup_side(P, (cy - rim) / d, k) - 2
    x_in = min(cx - 6, wall_bot - 5)
    if round_:
        out, inn = [], []
        for i in range(13):
            a = math.radians(-90 + 180 * i / 12)
            out.append((cx + reach * math.cos(a), cy + ry * math.sin(a)))
            inn.append((cx + (reach - g) * math.cos(a), cy + (ry - g) * math.sin(a)))
    else:
        R = cx + reach
        out = [(cx, y_top), (R - ch, y_top), (R, y_top + ch), (R, y_bot - ch), (R - ch, y_bot), (cx, y_bot)]
        Ri = R - g
        inn = [(cx, y_top + g), (Ri - 3, y_top + g), (Ri, y_top + g + 3), (Ri, y_bot - g - 3), (Ri - 3, y_bot - g),
               (cx, y_bot - g)]
    return [(x_in, out[0][1])] + out + [(x_in, out[-1][1]), (x_in, inn[-1][1])] + inn[::-1] + [(x_in, inn[0][1])]


def wall_band(P, depth, inset=1.2, k=2.0, n=14):
    """A shade band hugging the cup's right wall from under the rim to the bottom, widest in the middle."""
    rim, d = P["rim"], P["d"]
    rs = [(cup_side(P, 0.06 + 0.9 * i / n, k) - inset, rim + d * (0.06 + 0.9 * i / n)) for i in range(n + 1)]
    inner = [(x - depth * math.sin(math.pi * i / n) ** 0.7, y) for i, (x, y) in enumerate(rs)]
    return rs + inner[::-1]


def star(cx, cy, ro, ri, n=5, rot=-90.0):
    return [(cx + (ro if i % 2 == 0 else ri) * math.cos(math.radians(rot + 180.0 * i / n)),
             cy + (ro if i % 2 == 0 else ri) * math.sin(math.radians(rot + 180.0 * i / n))) for i in range(2 * n)]


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def round_corners(pts, radii, n=5):
    """Closed polygon with each corner i filleted at radius radii[i] (0 = sharp)."""
    out, k = [], len(pts)
    for i, (x, y) in enumerate(pts):
        rad = radii[i] if isinstance(radii, (list, tuple)) else radii
        if not rad:
            out.append((x, y))
            continue
        (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % k]
        ua, ub = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        da, db = ((ax - x) / ua, (ay - y) / ua), ((bx - x) / ub, (by - y) / ub)
        cut = min(rad, ua * 0.45, ub * 0.45)
        p0, p1 = (x + da[0] * cut, y + da[1] * cut), (x + db[0] * cut, y + db[1] * cut)
        for j in range(n + 1):
            tt = j / n
            out.append(((1 - tt) ** 2 * p0[0] + 2 * (1 - tt) * tt * x + tt * tt * p1[0],
                        (1 - tt) ** 2 * p0[1] + 2 * (1 - tt) * tt * y + tt * tt * p1[1]))
    return out


def draw_rounded(r, J, P):
    rim, t, d = P["rim"], P["t"], P["d"]
    sw, st, sb = P["stem"]
    ky, krx, kry = P["knob"]
    fy, ft, fb = P["foot"]
    ph, pw = P["plinth"]
    part(r, J, "body")
    r.poly(cup_pts(P, 16), "$gold", smooth=True)
    hp = handle_pts(P)
    r.poly(hp, "$gold", smooth=True)
    r.poly(mirror(hp), "$gold", smooth=True)
    r.capsule((0, st), (0, sb), sw, fill="$gold")
    r.ellipse(0, ky, krx, kry, "$gold")
    r.poly(round_corners([(-ft, fy), (ft, fy), (fb, -ph + 1), (-fb, -ph + 1)], [4, 4, 5, 5]), "$gold",
           smooth=True)
    r.poly(wall_band(P, 18, inset=4), "$gold.shade", smooth=True, stroke="none")
    r.ellipse(0, rim, t + 2, 8, "$gold")
    r.ellipse(0, rim + 1, t - 6, 4.5, "$gold.shade", stroke="none")
    ro = 13
    r.poly(star(0, rim + d * 0.42, ro, ro * 0.5), "$gold.shade", smooth=True, stroke="none")
    part(r, J, "base")
    r.rrect(-pw, -ph, 2 * pw, ph, 9, "$wood")
    r.rrect(-13, -ph + 7, 26, 10, 4, "$gold", stroke="none")


def draw_simple(r, J, P):
    rim, t, d = P["rim"], P["t"], P["d"]
    sw, st, sb = P["stem"]
    ky, krx, kry = P["knob"]
    fy, ft, fb = P["foot"]
    ph, pw = P["plinth"]
    w0 = sw + 3
    right = [(t, rim), (t * 0.95, rim + d * 0.38), (t * 0.7, rim + d * 0.74), (w0 + 2, rim + d)]
    cup = right + mirror(right[::-1])
    part(r, J, "body")
    r.poly(round_corners(cup, [3, 0, 0, 2, 2, 0, 0, 3]), "$gold")
    hp = handle_pts(P, k=2.0, round_=False)
    r.poly(hp, "$gold")
    r.poly(mirror(hp), "$gold")
    r.poly([(-sw, st), (sw, st), (sw + 2, sb), (-sw - 2, sb)], "$gold")
    r.poly(ngon(0, ky, krx, kry, 6), "$gold")
    foot = [(-ft, fy), (ft, fy), (fb, -ph + 1), (-fb, -ph + 1)]
    r.poly(round_corners(foot, 2), "$gold")
    _, dark = chord_split(cup, (-t * 0.2, rim + d + 4), (t + 4, rim + d * 0.2), least=6)
    if dark:
        r.poly(dark, "$gold.shade", stroke="none")
    _, dark = chord_split(foot, (fb * 0.2, -ph + 1), (ft + 4, fy - 2), least=4)
    if dark:
        r.poly(dark, "$gold.shade", stroke="none")
    r.poly(ngon(0, rim, t + 2, 7, 8, 22.5), "$gold")
    r.poly(ngon(0, rim + 1, t - 6, 4, 8, 22.5), "$gold.shade", stroke="none")
    r.poly(star(0, rim + d * 0.4, 13, 5.5), "$gold.shade", stroke="none")
    part(r, J, "base")
    plinth = [(-pw, -ph), (pw, -ph), (pw, 0), (-pw, 0)]
    r.poly(round_corners(plinth, 3), "$wood")
    _, dark = chord_split(plinth, (pw * 0.15, 0), (pw + 4, -ph * 0.85), least=5)
    if dark:
        r.poly(dark, "$wood.shade", stroke="none")
    r.poly([(-13, -ph + 7), (13, -ph + 7), (13, -ph + 16), (-13, -ph + 16)], "$gold", stroke="none")


def draw_professional(r, J, P):
    rim, t, d = P["rim"], P["t"], P["d"]
    sw, st, sb = P["stem"]
    ky, krx, kry = P["knob"]
    fy, ft, fb = P["foot"]
    ph, pw = P["plinth"]
    k = 2.6
    part(r, J, "body")
    r.poly(cup_pts(P, 18, k), "$gold", smooth=True)
    hp = handle_pts(P, k)
    r.poly(hp, "$gold", smooth=True)
    r.poly(mirror(hp), "$gold", smooth=True)
    r.poly(cup_pts(P, 18, k), "$gold", smooth=True, stroke="none")
    r.poly([(-sw, st), (sw, st), (sw + 2.5, sb), (-sw - 2.5, sb)], "$gold")
    r.ellipse(0, ky, krx, kry, "$gold")
    r.poly(round_corners([(-ft, fy), (ft, fy), (fb - 3, fy + 6), (fb, -ph), (-fb, -ph), (-fb + 3, fy + 6)],
                         [2, 2, 3, 1, 1, 3]), "$gold")
    rs = [(cup_side(P, i / 14, k) - 1.2, rim + 4 + (d - 6) * i / 14) for i in range(15)]
    inner = [(x - (9 if 0.1 < i / 14 < 0.95 else 4) * math.sin(math.pi * (i / 14) ** 0.8), y)
             for i, (x, y) in enumerate(rs)]
    r.poly(rs + inner[::-1], "$gold.shade", smooth=True, stroke="none")
    r.poly([(sw * 0.15, st + 2), (sw - 0.8, st + 2), (sw + 1.6, sb - 1), (sw * 0.3, sb - 1)], "$gold.shade",
           stroke="none")
    gx, gy = -t * 0.62, rim + 9
    r.poly([(gx, gy), (gx + 5, gy), (gx + 6, gy + d * 0.42), (gx + 3, gy + d * 0.46)], "#ffffff", smooth=True,
           stroke="none")
    r.ellipse(0, rim, t + 1.5, 6, "$gold")
    r.ellipse(0, rim + 0.8, t - 4, 3.6, "$inside")
    part(r, J, "base")
    r.rrect(-pw, -ph, 2 * pw, ph, 2.5, "$wood")
    r.poly([(pw * 0.62, -ph + 1.2), (pw - 1.2, -ph + 1.2), (pw - 1.2, -1.2), (pw * 0.62, -1.2)], "$wood.shade",
           stroke="none")
    r.rrect(-12, -ph + 7, 24, 10, 1.5, "$plaque")


COLOURS = {
    "rounded": {"gold": "#f0b040", "wood": "#a8643a", "line": "#5a3a10"},
    "simple": {"gold": "#ffd23f", "wood": "#b06a3c", "line": "#8c6512"},
    "professional": {"gold": "#e2b843", "inside": "#b88f2a", "plaque": "#d8ae3c", "wood": "#7f4f32",
                     "line": "#5a4518"},
}
SILVER = {
    "rounded": {"gold": "#b8c4d2", "line": "#3a4350"},
    "simple": {"gold": "#b8c4d2", "line": "#5c6672"},
    "professional": {"gold": "#c4cad1", "inside": "#9aa1aa", "plaque": "#b3bac2", "line": "#474d55"},
}
BRONZE = {
    "rounded": {"gold": "#d9813f", "line": "#4f2810"},
    "simple": {"gold": "#d9813f", "line": "#7f4518"},
    "professional": {"gold": "#c07a46", "inside": "#97582e", "plaque": "#b16e40", "line": "#4a2c18"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft half-egg cup with fat ring handles and a round knob on a soft plinth",
        "simple": "faceted cup with squared handles and a hexagon knob on a straight plinth",
        "professional": "tulip cup with slim handles, a stepped foot and a plinth with a plaque"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Trophy", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "silver", colours=SILVER[style])
    r.variant("colour", "bronze", colours=BRONZE[style])
    r.data["description"] = (f"{style.capitalize()} gold trophy cup with two handles on a wooden plinth: "
                             f"{LOOK[style]}; colour variants silver and bronze.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2b",
                                                  "trophy"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"trophy-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
