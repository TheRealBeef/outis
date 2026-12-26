#!/usr/bin/env python3
"""cooking (a frying pan with a fried egg) in every style (rounded, simple, professional) from one shared
structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the pan seen a little from above, handle on the right) + egg (its own part,
  pivot at the yolk: the toss state flips it up) + prop (steam puffs over the pan: an emitter, rising copies loop);
- ``PROPS``: proportions per style (rim ellipse, wall depth, handle, egg);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (fry, toss).

    python scripts/dev/assets/items/cooking.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cooking.py --style simple --save

States: ``fry`` = the rest drawing (egg in the pan); ``toss`` = the egg flipped up over the pan, turned. Rig
coords: y down, ground at y 0, x 0 under the pan centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, chord_split, crescent, ellipse_points, even, ribbon, soft,  # noqa: E402
                        spline, _shape_pts, in_px)

META = dict(id="cooking", name="cooking", emoji="1F373", group="food_drink", subgroup="food-prepared",
            tags=["cooking", "frying pan", "pan", "skillet", "fried egg", "egg", "breakfast", "kitchen", "fry"],
            kind="food", template="object_rigid", drawn="side", main="pan", tier=1,
            aliases=["frying pan", "fried egg", "skillet", "pan with egg"])

SKELETON = {"body": (None, 0, "body"), "egg": ("body", 2, None), "prop": ("body", 4, "prop")}

PROPS = {
    "rounded": {"rx": 62, "ry": 27, "d": 17, "base": 6, "lip": 7, "hl": 58, "hw0": 17, "hw1": 15, "hr": 14,
                "ew": 30, "eh": 15, "yk": 11, "gap": 26},
    "simple": {"rx": 62, "ry": 26, "d": 15, "base": 6, "lip": 6, "hl": 62, "hw0": 14, "hw1": 12, "hr": 14,
               "ew": 29, "eh": 14, "yk": 10, "gap": 12},
    "professional": {"rx": 64, "ry": 25, "d": 12, "base": 5, "lip": 4, "hl": 74, "hw0": 9, "hw1": 9, "hr": 14,
                     "ew": 30, "eh": 13, "yk": 9, "gap": 7},
}
PX_CM = 64 / 13.0
TOSS = {"y": in_px(-44), "rotate": -170}
STEAM_EMIT = {"preset": "steam", "copies": 3, "distance": 1.4}


def geo(P):
    """Centres: base ellipse (bottom on y 0) and rim ellipse (d higher)."""
    rb = P["rx"] - P["base"]
    ryb = P["ry"] * rb / P["rx"]
    cyb = -ryb
    cy = cyb - P["d"]
    return rb, ryb, cyb, cy


def joints(P):
    _, _, _, cy = geo(P)
    return {"body": (0.0, cy), "egg": (-6.0, cy + 2), "prop": (-4.0, cy - P["ry"] - P["gap"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=STEAM_EMIT if pid == "prop" else None)


def pan_hull(P, n=72):
    """Rim ellipse's top arc + base ellipse's bottom arc: the pan's outer silhouette (no handle)."""
    rb, ryb, cyb, cy = geo(P)
    top = [(x, y) for x, y in ellipse_points(0, cy, P["rx"], P["ry"], n) if y <= cy + 0.01]
    top.sort(key=lambda p: p[0])
    bot = [(x, y) for x, y in ellipse_points(0, cyb, rb, ryb, n) if y >= cyb - 0.01]
    bot.sort(key=lambda p: -p[0])
    return top + bot


def wall(P, n=72):
    """The front outer wall: rim ellipse's lower arc above, base ellipse's lower arc below."""
    rb, ryb, cyb, cy = geo(P)
    up = sorted([(x, y) for x, y in ellipse_points(0, cy, P["rx"], P["ry"], n) if y >= cy - 0.01],
                key=lambda p: p[0])
    bot = sorted([(x, y) for x, y in ellipse_points(0, cyb, rb, ryb, n) if y >= cyb - 0.01],
                 key=lambda p: -p[0])
    return up + bot


def handle_line(P):
    """Handle centre line: from inside the rim's right side out to the right, rising a little."""
    _, _, _, cy = geo(P)
    x0 = P["rx"] - 10
    x1 = P["rx"] + P["hl"]
    return [(x0, cy + 1), (x0 + 18, cy - 1), (x1 - 10, cy - P["hr"] + 2), (x1, cy - P["hr"])]


def egg_white(P, cx, cy, k=1.0):
    """A lumpy fried-egg white (a few soft lobes), foreshortened: half size ew x eh."""
    ew, eh = P["ew"] * k, P["eh"] * k
    lobes = [(0, 1.0), (50, 0.84), (100, 1.05), (160, 0.9), (215, 1.04), (270, 0.86), (320, 1.0)]
    pts = [(cx + ew * f * math.cos(math.radians(a)), cy + eh * f * math.sin(math.radians(a))) for a, f in lobes]
    return pts


# ── rounded: one soft chunky pan hull, a fat stubby handle with a round hang hole, a big blob egg, flat
# fills; one soft shade band down the lower right of the wall, no gloss ──

def draw_rounded(r, J, P):
    rb, ryb, cyb, cy = geo(P)
    part(r, J, "body")
    hl = even(spline(handle_line(P), per=6, closed=False), 4, closed=False)
    hx, hy = hl[-1]
    hand = soft(ribbon(hl, P["hw0"], P["hw1"]) , 6, 40)
    r.poly(hand, "$pan", smooth=True)
    r.circle(hx - 7, hy, 3.4, "$hole", stroke="none")  # hang hole
    r.poly(even(pan_hull(P), 3), "$pan", smooth=True)
    r.poly(crescent(0, cyb, rb - 4, ryb - 2, -15, 80, 9), "$pan.shade", smooth=True, stroke="none")
    r.ellipse(0, cy + 1, P["rx"] - P["lip"], P["ry"] - P["lip"] * 0.6, "$inside", stroke="none")
    part(r, J, "egg")
    ex, ey = J["egg"]
    r.poly(even(soft(egg_white(P, ex, ey), 9, 36), 3), "$white", smooth=True)
    r.circle(ex + 3, ey - 2, P["yk"], "$yolk", stroke="none")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.ellipse(tx - 14, ty - 2, 7, 5.6, "$steam", stroke="none")
    r.ellipse(tx + 4, ty - 7, 6, 5, "$steam", stroke="none")
    r.ellipse(tx + 20, ty - 1, 5.6, 4.6, "$steam", stroke="none")


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def draw_simple(r, J, P):
    rb, ryb, cyb, cy = geo(P)
    rx, ry = P["rx"], P["ry"]
    part(r, J, "body")
    hl = handle_line(P)
    x0, x1 = hl[0][0], hl[-1][0]
    y1 = hl[-1][1]
    w0, w1 = P["hw0"] / 2, P["hw1"] / 2
    hand = [(x0, cy - w0), (x0 + 18, cy - 1 - w0), (x1 - 3, y1 - w1), (x1, y1 - w1 + 3), (x1, y1 + w1 - 3),
            (x1 - 3, y1 + w1), (x0 + 18, cy - 1 + w0), (x0, cy + w0)]
    r.poly(hand, "$pan")
    r.poly([(x1 - 11, y1 - 2.5), (x1 - 5, y1 - 2.5), (x1 - 5, y1 + 2.5), (x1 - 11, y1 + 2.5)], "$hole",
           stroke="none")  # hang slot
    top = [p for p in facets(0, cy, rx, ry, 14) if p[1] <= cy + 0.01]
    bot = [p for p in facets(0, cyb, rb, ryb, 14) if p[1] >= cyb - 0.01]
    hull = sorted(top, key=lambda p: p[0]) + sorted(bot, key=lambda p: -p[0])
    r.poly(hull, "$pan")
    _, dark = chord_split(hull, (rx * 0.05, 1), (rx + 4, cy - ry * 0.2), least=6)
    if dark:
        r.poly(dark, "$pan.shade", stroke="none")
    r.poly(facets(0, cy + 1, rx - P["lip"], ry - P["lip"] * 0.6, 14), "$inside", stroke="none")
    part(r, J, "egg")
    ex, ey = J["egg"]
    r.poly(egg_white(P, ex, ey), "$white")
    yolk = facets(ex + 3, ey - 2, P["yk"], P["yk"] * 0.85, 8, 22.5)
    r.poly(yolk, "$yolk", stroke="none")
    _, yd = chord_split(yolk, (ex - 6, ey + 8), (ex + 14, ey - 6), least=3)
    if yd:
        r.poly(yd, "$yolk.shade", stroke="none")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.poly(facets(tx - 14, ty - 2, 7, 5.6, 7), "$steam", stroke="none")
    r.poly(facets(tx + 4, ty - 7, 6, 5, 7), "$steam", stroke="none")
    r.poly(facets(tx + 20, ty - 1, 5.6, 4.6, 6), "$steam", stroke="none")


# ── professional: real-ratio pan (low wall, thin lip), a long slim handle with a hang hole, a realistic egg
# with a yolk gloss; one hard shade on the wall's lower right, a gloss streak on the rim's top left ──

def draw_professional(r, J, P):
    rb, ryb, cyb, cy = geo(P)
    rx, ry = P["rx"], P["ry"]
    part(r, J, "body")
    hl = even(spline(handle_line(P), per=6, closed=False), 3, closed=False)
    hx, hy = hl[-1]
    hand = soft(ribbon(hl, P["hw0"], P["hw1"]), 3, 40)
    r.poly(hand, "$pan", smooth=True)
    r.poly(even(soft([(hx - 13, hy - 1.6), (hx - 5, hy - 2.2), (hx - 5, hy + 1.4), (hx - 13, hy + 2)], 1.5, 16),
                1.5), "$hole", smooth=True, stroke="none")  # hang slot
    r.poly(pan_hull(P), "$pan")
    r.poly(crescent(0, cyb, rb - 2, ryb - 1.5, -10, 85, 6), "$pan.shade", smooth=True, stroke="none")
    r.ellipse(0, cy + 0.5, rx - P["lip"], ry - P["lip"] * 0.6, "$inside")
    r.poly(crescent(0, cy + 0.5, rx - P["lip"] - 1, ry - P["lip"] * 0.6 - 1, 190, 320, 5), "$inside.shade",
           smooth=True, stroke="none")
    gx, gy = -rx * 0.58, cy - ry * 0.66
    r.poly(even(soft([(gx - 8, gy + 4), (gx + 10, gy - 3.5), (gx + 11, gy - 1.5), (gx - 7, gy + 6)], 1.5, 16), 1.5),
           "$pan.light", smooth=True, stroke="none")
    part(r, J, "egg")
    ex, ey = J["egg"]
    r.poly(even(spline(egg_white(P, ex, ey), per=5), 2), "$white", smooth=True)
    r.poly(crescent(ex, ey, P["ew"] - 3, P["eh"] - 2, 20, 120, 3), "$white.shade", smooth=True, stroke="none")
    yx, yy, yk = ex + 3, ey - 2, P["yk"]
    r.ellipse(yx, yy, yk, yk * 0.82, "$yolk")
    r.poly(crescent(yx, yy, yk - 1, yk * 0.82 - 1, 0, 120, 2.6), "$yolk.shade", smooth=True, stroke="none")
    r.poly(even(soft([(yx - 6, yy - 1), (yx - 2, yy - 5.5), (yx, yy - 4.5), (yx - 4.5, yy + 0.5)], 1, 12), 1),
           "#ffffff", smooth=True, stroke="none")
    part(r, J, "prop")
    tx, ty = J["prop"]
    r.ellipse(tx - 14, ty - 2, 6, 4.8, "$steam", stroke="none")
    r.ellipse(tx + 4, ty - 7, 5.2, 4.2, "$steam", stroke="none")
    r.ellipse(tx + 19, ty - 1, 4.8, 3.9, "$steam", stroke="none")


COLOURS = {
    "rounded": {"pan": "#7d8592", "inside": "#3d4149", "hole": "#2b2f36", "white": "#ffffff", "yolk": "#ffb81f",
                "steam": "#adb7c4", "line": "#22252b"},
    "simple": {"pan": "#7a828e", "inside": "#40444c", "hole": "#2e3239", "white": "#ffffff", "yolk": "#ffc22e",
               "steam": "#adb7c4", "line": "#2e3239"},
    "professional": {"pan": "#737a84", "inside": "#555a63", "hole": "#2c2f34", "white": "#fbfaf6",
                     "yolk": "#e8a83a", "steam": "#b5beca", "line": "#262a30"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky toy pan with a fat stubby handle and a big blob egg",
        "simple": "crisp cut-card facets, a squared handle",
        "professional": "clean clipart at real ratios, a long slim handle, a glossy yolk"}


def build(style: str) -> Rig:
    """One style of the pan: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cooking", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    pts = [q for p in r.data["parts"] for q in _shape_pts(p.get("shapes") or [])]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    r.asset(style=style, size_cm={"h": round(-min(ys) / PX_CM, 1), "w": round((max(xs) - min(xs)) / PX_CM, 1)},
            **META)
    r.view("side", {})
    r.state("fry", {"egg": {"rotate": 0, "y": 0}})
    r.state("toss", {"egg": dict(TOSS)})
    r.data["description"] = (f"{style.capitalize()} cooking: a charcoal frying pan seen a little from above, handle "
                             f"right, a fried egg (white and yellow yolk) in it, steam rising; states fry and toss "
                             f"(the egg flipped up); {LOOK[style]}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "cooking"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cooking-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
