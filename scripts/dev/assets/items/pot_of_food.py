#!/usr/bin/env python3
"""Pot of food (a stew pot) in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the pot wall, rim, two side lug handles and the stew heaped over the rim)
  + prop (steam puffs over the stew: an emitter, rising copies loop);
- ``PROPS``: proportions per style (wall, rim, stew mound, lugs, steam gap);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view.

    python scripts/dev/assets/items/pot_of_food.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/pot_of_food.py --style simple --save

One piece (nothing hinges): the default food motion and the steam emitter animate it. Rig coords: y down,
ground at y 0, x 0 under the pot centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, band, chord_split, clip, crescent, ellipse_points, even, soft,  # noqa: E402
                        spline, _shape_pts)

META = dict(id="pot_of_food", name="pot of food", emoji="1F372", group="food_drink", subgroup="food-prepared",
            tags=["pot", "stew", "soup", "food", "cooking", "hot", "meal", "dinner", "kitchen", "casserole"],
            kind="food", template="object_rigid", drawn="side", main="pot", tier=1,
            aliases=["stew", "pot of stew", "soup pot", "hot pot"])

SKELETON = {"body": (None, 0, "body"), "prop": ("body", 4, "prop")}

PROPS = {
    "rounded": {"wy": -66, "wt": 62, "wb": 56, "rh": 13, "ro": 5, "sh": 24, "sw": 54,
                "ly": -50, "lr": 18, "lh": 9, "gap": 14},
    "simple": {"wy": -66, "wt": 60, "wb": 56, "rh": 11, "ro": 4, "sh": 21, "sw": 54,
               "ly": -50, "lr": 17, "lh": 8, "gap": 12},
    "professional": {"wy": -68, "wt": 64, "wb": 61, "rh": 9, "ro": 3, "sh": 17, "sw": 58,
                     "ly": -56, "lr": 16, "lh": 7, "gap": 8},
}
STEAM_EMIT = {"preset": "steam", "copies": 3, "distance": 1.4}


def rim_top(P):
    return P["wy"] - P["rh"]


def joints(P):
    return {"body": (0.0, P["wy"] / 2), "prop": (0.0, rim_top(P) - P["sh"] - P["gap"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=STEAM_EMIT if pid == "prop" else None)


def mound(P, n=40):
    """The stew heaped over the rim: the upper half of an ellipse sitting on the rim's top line (closed a
    little below it, so the rim covers the join)."""
    cy = rim_top(P) + 4
    return [(round(-P["sw"] * math.cos(math.pi * i / n), 2), round(cy - (P["sh"] + 4) * math.sin(math.pi * i / n), 2))
            for i in range(n + 1)]


def draw_rounded(r, J, P):
    wy, wt, wb, rh, ro = P["wy"], P["wt"], P["wb"], P["rh"], P["ro"]
    top = rim_top(P)
    part(r, J, "body")
    r.poly(even(soft([(-wt + 2, wy + 2), (wt - 2, wy + 2), (wb, 0), (-wb, 0)], [6, 6, 22, 22], 30), 3),
           "$pot", smooth=True)
    for s in (1, -1):
        x0 = s * (wt - 4)
        r.capsule((x0, P["ly"]), (x0 + s * P["lr"], P["ly"]), P["lh"], fill="$pot")
    r.poly(even(soft(mound(P), 10, 30), 3), "$stew", smooth=True)
    r.capsule((-wt - ro + rh / 2, wy - rh / 2), (wt + ro - rh / 2, wy - rh / 2), rh / 2, fill="$pot")
    r.ellipse(-26, top - 9, 10, 6.5, "$carrot", stroke="none", rotate=-12)
    r.ellipse(14, top - 14, 9, 7, "$potato", stroke="none")
    r.ellipse(34, top - 6, 8, 5.5, "$carrot", stroke="none", rotate=15)
    r.ellipse(-4, top - 18, 6.5, 4.5, "$herb", stroke="none", rotate=-25)
    r.ellipse(-42, top - 4, 6, 4, "$herb", stroke="none", rotate=20)
    r.poly(crescent(0, wy * 0.5, wt - 11, -wy * 0.5 - 9, -35, 62, 13), "$pot.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.ellipse(tx - 10, ty + 2, 7.5, 6, "$steam", stroke="none")
    r.ellipse(tx + 8, ty - 6, 6, 5, "$steam", stroke="none")


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def draw_simple(r, J, P):
    wy, wt, wb, rh, ro = P["wy"], P["wt"], P["wb"], P["rh"], P["ro"]
    top = rim_top(P)
    part(r, J, "body")
    wall = [(-wt, wy + 1), (wt, wy + 1), (wb, -4), (wb - 4, 0), (-wb + 4, 0), (-wb, -4)]
    r.poly(wall, "$pot")
    for s in (1, -1):
        x0, x1 = s * (wt - 6), s * (wt + P["lr"])
        y0, y1 = P["ly"] - P["lh"], P["ly"] + P["lh"]
        r.poly([(x0, y0), (x1 - s * 3, y0), (x1, y0 + 3), (x1, y1 - 3), (x1 - s * 3, y1), (x0, y1)], "$pot")
    sw, sh = P["sw"], P["sh"]
    r.poly([(-sw, top + 4), (-sw + 4, top - sh * 0.5), (-sw * 0.62, top - sh * 0.88), (-sw * 0.2, top - sh),
            (sw * 0.2, top - sh), (sw * 0.62, top - sh * 0.88), (sw - 4, top - sh * 0.5), (sw, top + 4)],
           "$stew")
    rim = [(-wt - ro, wy), (-wt - ro, wy - rh + 2), (-wt - ro + 2, wy - rh), (wt + ro - 2, wy - rh),
           (wt + ro, wy - rh + 2), (wt + ro, wy)]
    r.poly(rim, "$pot")
    r.poly(facets(-26, top - 8, 9, 6, 6, 10), "$carrot", stroke="none")
    r.poly(facets(13, top - 13, 8.5, 6.5, 6), "$potato", stroke="none")
    r.poly(facets(34, top - 6, 7.5, 5, 6, -10), "$carrot", stroke="none")
    r.poly([(-10, top - 14), (-2, top - 20), (2, top - 17), (-6, top - 12)], "$herb", stroke="none")
    r.poly([(-46, top - 2), (-40, top - 8), (-36, top - 6), (-42, top - 1)], "$herb", stroke="none")
    lit, dark = chord_split(wall, (wb * 0.1, 0), (wt, wy * 0.55), least=6)
    if dark:
        r.poly(dark, "$pot.shade", stroke="none")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.poly(facets(tx - 9, ty + 2, 7, 5.6, 7), "$steam", stroke="none")
    r.poly(facets(tx + 8, ty - 6, 5.6, 4.6, 6), "$steam", stroke="none")


def draw_professional(r, J, P):
    wy, wt, wb, rh, ro = P["wy"], P["wt"], P["wb"], P["rh"], P["ro"]
    top = rim_top(P)
    part(r, J, "body")
    for s in (1, -1):
        x0, x1 = s * (wt - 4), s * (wt + P["lr"])
        y0, y1 = P["ly"] - P["lh"], P["ly"] + P["lh"]
        r.poly([(x0, y0), (x1 - s * 5, y0 - 1), (x1, y0 + 3), (x1 - s * 1, y1 - 2), (x1 - s * 5, y1),
                (x0, y1 + 2)], "$pot")
    wall = band([(wy, wt), (wy * 0.6, wt + 1.5), (wy * 0.25, wt), (-6, wb + 1), (-1.5, wb - 3), (0, wb - 6)])
    r.poly(spline(wall, per=4), "$pot")
    sw, sh = P["sw"], P["sh"]
    surf = spline([(-sw, top + 3), (-sw + 6, top - sh * 0.45), (-sw * 0.55, top - sh * 0.8), (-sw * 0.25, top - sh),
                   (sw * 0.1, top - sh * 0.92), (sw * 0.4, top - sh * 0.98), (sw * 0.72, top - sh * 0.62),
                   (sw - 3, top - sh * 0.25), (sw, top + 3)], per=5)
    r.poly(surf, "$stew")
    r.poly([(sw * 0.2, top + 2), (sw * 0.45, top - sh * 0.6), (sw * 0.72, top - sh * 0.58),
            (sw - 4, top - sh * 0.22), (sw - 1, top + 2)], "$stew.shade", stroke="none")
    rim = [(-wt - ro, wy), (-wt - ro, wy - rh + 2), (-wt - ro + 2, wy - rh), (wt + ro - 2, wy - rh),
           (wt + ro, wy - rh + 2), (wt + ro, wy)]
    r.poly(rim, "$pot")
    r.poly([(-wt - ro + 1, wy - 2.5), (wt + ro - 1, wy - 2.5), (wt + ro - 1, wy), (-wt - ro + 1, wy)],
           "$pot.shade", stroke="none")
    r.ellipse(-30, top - 9, 8, 5, "$carrot", rotate=-10)
    r.ellipse(30, top - 9, 7, 4.5, "$carrot", rotate=12)
    r.poly([(2, top - 11), (12, top - 14), (16, top - 7), (6, top - 4)], "$potato")
    r.poly([(-16, top - 10), (-8, top - 15), (-5, top - 12.5), (-12, top - 8.5)], "$herb")
    r.poly([(-48, top - 3), (-42, top - 9), (-39, top - 7), (-44, top - 2)], "$herb")
    r.poly([(wt * 0.66, wy + 3), (wt - 2.5, wy + 3), (wt - 1, wy * 0.6), (wt - 2.5, wy * 0.25), (wb - 3, -5),
            (wb - 8, -3.5), (wb * 0.6, -3.5)], "$pot.shade", stroke="none")
    for s in (1, -1):
        x0, x1, y1 = s * (wt + 1), s * (wt + P["lr"] - 1.5), P["ly"] + P["lh"]
        r.poly([(x0, y1 - 2.5), (x1, y1 - 3.5), (x1 - s * 4, y1 - 0.8), (x0, y1 + 0.8)], "$pot.shade", stroke="none")
    gx, gy = -wt * 0.72, wy * 0.78
    r.poly(even(soft([(gx + 1, gy + 16), (gx + 3, gy + 2), (gx + 9, gy - 3), (gx + 6, gy + 3), (gx + 4, gy + 16)],
                     2, 18), 2), "#ffffff", smooth=True, stroke="none")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.ellipse(tx - 9, ty + 2, 6, 4.8, "$steam", stroke="none")
    r.ellipse(tx + 7, ty - 5, 4.8, 3.9, "$steam", stroke="none")


COLOURS = {
    "rounded": {"pot": "#e8443a", "stew": "#c0672c", "carrot": "#ff9a2e", "potato": "#fff3dc", "herb": "#5cc46a",
                "steam": "#adb7c4", "line": "#5a1410"},
    "simple": {"pot": "#e8443a", "stew": "#c0672c", "carrot": "#ff9a2e", "potato": "#fff3dc", "herb": "#5cc46a",
               "steam": "#adb7c4", "line": "#8f2a24"},
    "professional": {"pot": "#c94a3f", "stew": "#a85f32", "carrot": "#d9843a", "potato": "#f8efdc",
                     "herb": "#4e9a58", "steam": "#b5beca", "line": "#501d19"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the pot of food: the shared skeleton and metadata, that style's drawing and view."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Pot of food", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    pts = [q for p in r.data["parts"] for q in _shape_pts(p.get("shapes") or [])]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    px = 6.0
    r.asset(style=style, size_cm={"h": round(-min(ys) / px, 1), "w": round((max(xs) - min(xs)) / px, 1)}, **META)
    r.view("side", {})
    look = {"rounded": "a chunky toy pot with round lugs", "simple": "crisp cut-card blocks and a faceted mound",
            "professional": "clean clipart at real ratios with loop handles"}[style]
    r.data["description"] = (f"{style.capitalize()} red stew pot heaped with orange-brown stew (carrot, potato and "
                             f"herb chunks), side view, two side handles, steam rising; {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "pot_of_food"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"pot_of_food-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
