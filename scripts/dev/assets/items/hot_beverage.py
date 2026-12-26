#!/usr/bin/env python3
""""hot beverage" (a mug of hot coffee) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/hot_beverage.py                       # every style: check sheets (no save)
    python scripts/dev/assets/items/hot_beverage.py --style simple --save # check, and save when clear

Rig coords face right, y down, ground at y 0, x 0 under the mug centre. Side view only (object_rigid): a mug
seen a touch from above (rim and coffee show), handle on the right, steam on the prop part (it sways).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="hot_beverage", name="hot beverage", emoji="2615", group="food_drink", subgroup="drink",
            tags=["mug", "coffee", "tea", "cup", "drink", "hot", "beverage"], kind="food", template="object_rigid",
            size_cm={"h": 16, "w": 10.8, "d": 8.4}, ground=[0, 0], drawn="side", main="mug", tier=1,
            aliases=["coffee", "tea", "mug", "cup of coffee", "cup of tea"])

SKELETON = {"body": (None, 0), "prop": ("body", 4)}

PROPS = {
    "rounded": {"h": 88, "top": 43, "foot": 40, "bow": 3, "reach": 29, "grip": 10.5, "rim": 8, "steam": 56},
    "simple": {"h": 92, "top": 42, "foot": 39, "reach": 26, "grip": 11, "rim": 7, "steam": 58},
    "professional": {"h": 94, "top": 41, "foot": 37, "reach": 25, "grip": 9.5, "rim": 7, "steam": 58},
}


STEAM_PIVOT = 1.0
STEAM_SWING = 1.5
STEAM_GAP = {"rounded": 11, "simple": 10, "professional": 4}


def joints(P):
    return {"body": (0, -P["h"] * 0.5), "prop": (0, -P["h"] * (1 - STEAM_PIVOT))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)
    if pid == "prop":
        r.data["parts"][-1]["swing"] = STEAM_SWING
    return r


def wall_x(P, y):
    """Mug wall x (right side) at height y (y < 0): straight taper from the foot to the rim."""
    t = -y / P["h"]
    return P["foot"] + (P["top"] - P["foot"]) * t


def handle_pts(P, round_=True):
    """A closed C (outer arc then inner arc) whose ends tuck into the mug wall, so no closing edge shows."""
    h, reach, g = P["h"], P["reach"], P["grip"]
    y_top, y_bot = -h * 0.82, -h * 0.3
    cy, ry = (y_top + y_bot) / 2, (y_bot - y_top) / 2
    x_in = wall_x(P, cy) - 8 + P.get("bow", 0)
    cx = wall_x(P, cy) - 2 + P.get("bow", 0)
    out, inn = [], []
    if round_:
        for i in range(13):
            a = math.radians(-90 + 180 * i / 12)
            out.append([cx + (reach + 2) * math.cos(a), cy + ry * math.sin(a)])
            inn.append([cx + (reach + 2 - g) * math.cos(a), cy + (ry - g) * math.sin(a)])
    else:
        R, ch = cx + reach + 2, 7
        out = [[cx, y_top], [R - ch, y_top], [R, y_top + ch], [R, y_bot - ch], [R - ch, y_bot], [cx, y_bot]]
        Ri = R - g
        inn = [[cx, y_top + g], [Ri - 3, y_top + g], [Ri, y_top + g + 3], [Ri, y_bot - g - 3], [Ri - 3, y_bot - g],
               [cx, y_bot - g]]
    return [[x_in, out[0][1]]] + out + [[x_in, out[-1][1]], [x_in, inn[-1][1]]] + inn[::-1] + [[x_in, inn[0][1]]]


def wisp(x0, y0, length, amp, w, phase=0.0, n=9, tip=0.4):
    """A tapered S-curve of steam rising from: w wide at the bottom, a point at the top."""
    left, right = [], []
    for i in range(n + 1):
        s = i / n
        x = x0 + amp * math.sin(math.tau * 0.85 * s + phase)
        y = y0 - length * s
        half = (w * 0.5 - tip) * (1 - s) ** 0.8 + tip
        dx = amp * math.tau * 0.85 * math.cos(math.tau * 0.85 * s + phase) / length
        k = 1 / math.sqrt(1 + dx * dx)
        left.append([x - half * k, y - half * k * dx])
        right.append([x + half * k, y + half * k * dx])
    return left + right[::-1]


STEAM = ((-17, 0.72, 4.5, 0.3), (0, 1.0, 5, 0.0), (17, 0.8, 4.5, 0.5))


def _steam(r, J, P, w, smooth, tip=0.4, gap=4):
    part(r, J, "prop")
    base = -P["h"] - P["rim"] - gap
    rise = P["steam"] + 4 - gap
    for x, share, amp, ph in STEAM:
        r.poly(wisp(x, base, rise * share, amp, w, ph, tip=tip), "$steam", smooth=smooth, stroke="none")


def _body_pts(P, chamfer):
    h, t, f = P["h"], P["top"], P["foot"]
    return [[-t, -h], [t, -h], [f + 0.4, -chamfer], [f - chamfer, 0], [-f + chamfer, 0], [-f - 0.4, -chamfer]]


def round_corners(pts, radii, n=6):
    """Closed polygon with each corner i filleted at radius radii[i] (0 = sharp): straight sides, round corners."""
    out, k = [], len(pts)
    for i, (x, y) in enumerate(pts):
        rad = radii[i]
        if not rad:
            out.append([x, y])
            continue
        (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % k]
        ua, ub = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        da, db = ((ax - x) / ua, (ay - y) / ua), ((bx - x) / ub, (by - y) / ub)
        cut = min(rad, ua * 0.45, ub * 0.45)
        p0, p1 = (x + da[0] * cut, y + da[1] * cut), (x + db[0] * cut, y + db[1] * cut)
        for j in range(n + 1):
            t = j / n
            out.append([(1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * x + t * t * p1[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * y + t * t * p1[1]])
    return out


def draw_simple(r, J, P):
    h, t, rim = P["h"], P["top"], P["rim"]
    part(r, J, "body").poly(handle_pts(P, round_=False), "$mug")
    r.poly(_body_pts(P, 6), "$mug")
    r.poly([[t * 0.5, -h + rim], [t - 0.3, -h + rim], [P["foot"] + 0.2, -6], [P["foot"] - 6, 0],
            [P["foot"] * 0.48, 0]], "$mug.shade", stroke="none")
    r.poly(facet_oval(0, -h, t, rim), "$mug")
    r.poly(facet_oval(0, -h + 1, t - 6, rim - 2.5), "$coffee", stroke="none")
    _steam(r, J, P, 10, smooth=False, gap=STEAM_GAP["simple"])


def facet_oval(cx, cy, rx, ry):
    """A flat hexagon in an ellipse's box: simple draws round things as a few straight facets."""
    return [[cx - rx, cy], [cx - rx * 0.62, cy - ry], [cx + rx * 0.62, cy - ry], [cx + rx, cy],
            [cx + rx * 0.62, cy + ry], [cx - rx * 0.62, cy + ry]]


def draw_professional(r, J, P):
    h, t, f, rim = P["h"], P["top"], P["foot"], P["rim"]
    part(r, J, "body").poly(handle_pts(P), "$mug", smooth=True)
    r.poly(round_corners([[-t, -h], [t, -h], [f, 0], [-f, 0]], [0, 0, 7, 7]), "$mug")
    r.poly([[t * 0.46, -h + rim], [t - 0.3, -h + rim], [f + 0.2, -6], [f - 1.5, -1.5], [f - 6, 0], [t * 0.36, 0]],
           "$mug.shade", stroke="none")
    gx, gy = -t * 0.62, -h + rim + 8
    r.poly([[gx, gy], [gx + 6, gy], [gx + 4.5, gy + h * 0.46], [gx + 1.5, gy + h * 0.46]], "#ffffff", smooth=True,
           stroke="none")
    r.ellipse(0, -h, t, rim, "$mug")
    r.ellipse(0, -h + 1, t - 5, rim - 2.2, "$coffee")
    _steam(r, J, P, 9, smooth=True, gap=STEAM_GAP["professional"])


COLOURS = {
    "rounded": {"mug": "#fff3dc", "coffee": "#6b3a1e", "steam": "#adb7c4", "line": "#6b5238"},
    "simple": {"mug": "#fff3dc", "coffee": "#6b3a1e", "steam": "#adb7c4", "line": "#774122"},
    "professional": {"mug": "#f3f5f7", "coffee": "#5d3a24", "steam": "#b5beca", "line": "#2f3640"},
}
DRAW = {"rounded": None, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    if style == "rounded":
        sys.path.insert(0, os.path.join(ROOT, "scripts", "dev", "assets", "items"))
        import _rounded
        return _rounded.build("hot_beverage")
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hot beverage", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} mug of hot coffee, side view; the steam sways.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c",
                                                  "hot_beverage"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hot_beverage-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
