#!/usr/bin/env python3
""""mouse trap" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden board, base on y 0) + pedal (the bait plate) + cheese + spring (coils on the
  hinge line) + bar_l / bar_r (far / near arm of the U-shaped snap bar) + cross (the bar's end, hung on the near arm)
  + rod (the hold-down rod) + bait (drawing-less: where another bait goes), the same in every style;
- ``PROPS``: per style the board, wire thickness, coil and cheese sizes;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the states set, sprung and empty.

    python scripts/dev/assets/items/mouse_trap.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/mouse_trap.py --style simple --save

Long side of a wooden snap trap seen a little from above and from the right. The bar's hinge runs across the board
(the depth direction), so each arm turns about its own hinge point by the same angle while the cross piece counter-turns
and keeps its direction: the swing is exact in every frame.

Board coords: s along the front edge from the left, t across it (0 front, 1 back), h up from the board's top.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, clip, convex, fillet, shade_split, soft  # noqa: E402

META = dict(id="mouse_trap", name="mouse trap", emoji="1FAA4", group="objects", subgroup="household",
            tags=["mouse trap", "mousetrap", "trap", "snap trap", "mouse", "cheese", "bait", "pest"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=2,
            aliases=["mousetrap", "rat trap", "snap trap"])

SKELETON = {"body": (None, 0), "pedal": ("body", 1), "bar_l": ("body", 2), "spring": ("body", 3),
            "cheese": ("body", 4), "bar_r": ("body", 6), "cross": ("bar_r", 7), "rod": ("body", 8),
            "bait": ("body", 4)}

# L, d, th: board length, depth offset, thickness; hs: hinge; A: bar arm; t: near / far arm; w: wire radius;
# coil: radius; ch: cheese (length, height, start s); rod: hinge s, catch s
PROPS = {
    "rounded": {"L": 180, "d": (46, 68), "th": 24, "hs": 88, "A": 66, "t": (0.17, 0.83), "w": 4.4, "coil": 9,
                "ch": (46, 50, 98), "cd": (13, 19), "rod": (12, 96), "pedal": (94, 156, 0.25, 0.75)},
    "simple": {"L": 190, "d": (46, 62), "th": 20, "hs": 91, "A": 72, "t": (0.15, 0.85), "w": 3.6, "coil": 8,
               "ch": (46, 44, 103), "cd": (13, 17), "rod": (9, 101), "pedal": (99, 163, 0.25, 0.75)},
    "professional": {"L": 208, "d": (44, 54), "th": 13, "hs": 101, "A": 84, "t": (0.13, 0.87), "w": 2.1, "coil": 6,
                     "ch": (42, 33, 121), "cd": (13, 16), "rod": (9, 113), "pedal": (111, 175, 0.24, 0.76)},
}
COLOURS = {
    "rounded": {"wood": "#e09a4e", "metal": "#c3cedb", "plate": "#e8443a", "cheese": "#ffd23f", "line": "#5a3214"},
    "simple": {"wood": "#d29552", "metal": "#c3cedb", "plate": "#e8443a", "cheese": "#ffd23f", "line": "#7a4f26"},
    "professional": {"wood": "#c99a66", "metal": "#a9b0b8", "plate": "#b8863c", "cheese": "#e2b843",
                     "line": "#4d3722"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
WIDTH_CM = 12.0
SWING = 178


def at(P, s, t, h=0.0):
    return (round(s + t * P["d"][0], 2), round(-P["th"] - t * P["d"][1] - h, 2))


def quad(P, s0, s1, t0, t1, h=0.0):
    return [at(P, s0, t0, h), at(P, s1, t0, h), at(P, s1, t1, h), at(P, s0, t1, h)]


def faces(P):
    """Board: silhouette, top, near edge, right end."""
    L, (dx, dy), th = P["L"], P["d"], P["th"]
    f0, f1, e1 = (0, 0), (L, 0), (L + dx, -dy)
    tl, tr, br, bl = quad(P, 0, L, 0, 1)
    return [f0, f1, e1, br, bl, tl], [tl, tr, br, bl], [f0, f1, tr, tl], [f1, e1, br, tr]


def wedge(P):
    """Cheese (tip left, thick end right): silhouette, near face, sloped top, thick end."""
    (n, h, s), (dx, dy) = P["ch"], P["cd"]
    x, y = at(P, s, 0.5)
    x, y = x - dx / 2, y + dy / 2
    a, b, c = (x, y), (x + n, y), (x + n, y - h)
    a2, b2, c2 = [(p[0] + dx, p[1] - dy) for p in (a, b, c)]
    return convex([a, b, c, a2, b2, c2]), [a, b, c], [a, c, c2, a2], [b, b2, c2, c]


def part(r, P, pid):
    t0, t1 = P["t"]
    lift = P["w"]
    J = {"body": (P["L"] / 2, 0), "pedal": at(P, P["pedal"][0], 0.5), "spring": at(P, P["hs"], 0.5, lift),
         "cheese": at(P, P["ch"][2] + P["ch"][0] / 2, 0.5), "bait": at(P, P["ch"][2] + P["ch"][0] / 2, 0.5),
         "bar_r": at(P, P["hs"], t0, lift), "bar_l": at(P, P["hs"], t1, lift),
         "cross": at(P, P["hs"] - P["A"], t0, lift), "rod": at(P, P["rod"][0], 0.5, lift * 2)}
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def stick(a, b, w, end=None):
    """A straight square-ended bar from a to b, ``w`` half wide, reaching ``end`` past both ends."""
    n = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
    e = w if end is None else end
    a, b = (a[0] - ux * e, a[1] - uy * e), (b[0] + ux * e, b[1] + uy * e)
    return [(a[0] + uy * w, a[1] - ux * w), (b[0] + uy * w, b[1] - ux * w),
            (b[0] - uy * w, b[1] + ux * w), (a[0] - uy * w, a[1] + ux * w)]


def wires(r, P, square=False):
    """The snap bar (set: lying to the left) and the hold-down rod over it, hooked on the bait plate."""
    w, hs, A, (t0, t1) = P["w"], P["hs"], P["A"], P["t"]
    s0, s1 = P["rod"]
    for pid, a, b in (("bar_l", at(P, hs, t1, w), at(P, hs - A, t1, w)),
                      ("bar_r", at(P, hs, t0, w), at(P, hs - A, t0, w)),
                      ("cross", at(P, hs - A, t0, w), at(P, hs - A, t1, w)),
                      ("rod", at(P, s0, 0.5, w * 2), at(P, s1, 0.5, w * 2))):
        part(r, P, pid)
        if square:
            r.poly(stick(a, b, w, w * 0.8), "$metal")
        else:
            r.capsule(a, b, w, fill="$metal")


def coils(P):
    """(start t, end t) of the two coils on the hinge line, inside the arms."""
    t0, t1 = P["t"]
    return (t0 + 0.02, t0 + 0.24), (t1 - 0.24, t1 - 0.02)


def draw_rounded(r, P):
    sil, top, near, end = faces(P)
    part(r, P, "body").poly(soft(sil, [9, 9, 9, 13, 13, 9], 60), "$wood.shade", smooth=True)
    r.poly(soft(top, [6, 6, 13, 13], 44), "$wood", stroke="none", smooth=True)
    part(r, P, "pedal").poly(soft(quad(P, *P["pedal"]), 7, 28), "$plate", stroke="none", smooth=True)
    part(r, P, "spring")
    for a, b in coils(P):
        r.capsule(at(P, P["hs"], a, P["w"]), at(P, P["hs"], b, P["w"]), P["coil"], fill="$metal.shade")
    for t in (0.26, 0.74):
        turn = stick(at(P, P["hs"], t - 0.04, P["w"]), at(P, P["hs"], t + 0.04, P["w"]), P["coil"] - 1, 0)
        r.poly(soft(turn, 1.5, 20), "$metal", stroke="none", smooth=True)
    hull, face, slope, thick_end = wedge(P)
    part(r, P, "cheese").poly(soft(hull, 6, 34), "$cheese", smooth=True)
    inner = fillet(hull, 6)
    r.poly(clip(thick_end, inner), "$cheese.shade", stroke="none")
    x, y = face[0]
    n, h = P["ch"][:2]
    for u, v, k in ((0.72, 0.4, 0.13), (0.43, 0.17, 0.09)):
        r.circle(x + n * u, y - h * v, h * k, "$cheese.shade", stroke="none")
    wires(r, P)


def draw_simple(r, P):
    sil, top, near, end = faces(P)
    part(r, P, "body").poly(fillet(sil, 3, 2), "$wood.shade")
    r.poly(fillet(top, 2, 2), "$wood", stroke="none")
    part(r, P, "pedal").poly(fillet(quad(P, *P["pedal"]), 2, 2), "$plate", stroke="none")
    part(r, P, "spring")
    for a, b in coils(P):
        r.poly(stick(at(P, P["hs"], a, P["w"]), at(P, P["hs"], b, P["w"]), P["coil"], 2), "$metal.shade")
        m = (a + b) / 2
        r.poly(stick(at(P, P["hs"], m - 0.045, P["w"]), at(P, P["hs"], m + 0.045, P["w"]), P["coil"], 0), "$metal",
               stroke="none")
    hull, face, slope, thick_end = wedge(P)
    part(r, P, "cheese").poly(fillet(hull, 2, 2), "$cheese")
    r.poly(clip(thick_end, fillet(hull, 2, 2)), "$cheese.shade", stroke="none")
    x, y = face[0]
    n, h = P["ch"][:2]
    for u, v, k in ((0.72, 0.4, 0.14), (0.42, 0.17, 0.095)):
        r.poly([(x + n * u + h * k * math.cos(math.radians(22.5 + 45 * i)),
                 y - h * v + h * k * math.sin(math.radians(22.5 + 45 * i))) for i in range(8)],
               "$cheese.shade", stroke="none")
    wires(r, P, square=True)


def draw_professional(r, P):
    sil, top, near, end = faces(P)
    part(r, P, "body").poly(fillet(sil, 1.5, 2), "$wood")
    r.poly(clip(near, fillet(sil, 1.5, 2)), "$wood.shade", stroke="none")
    r.poly(clip(end, fillet(sil, 1.5, 2)), "$wood.shade", stroke="none")
    r.poly(quad(P, 6, P["L"] * 0.94, 0.9, 0.965), "$wood.light", stroke="none")
    part(r, P, "pedal").poly(fillet(quad(P, *P["pedal"]), 2, 2), "$plate")
    s0, _, t0, t1 = P["pedal"]
    r.poly(quad(P, s0 + 3, s0 + 7, t0 + 0.06, t1 - 0.06), "$plate.light", stroke="none")
    part(r, P, "spring")
    c, w = P["coil"], P["w"]
    for a, b in coils(P):
        for i in range(4):
            x, y = at(P, P["hs"], a + (b - a) * i / 3, w)
            r.capsule((x - c, y + 1.5), (x + c, y - 1.5), w * 0.95, fill="$metal")
    hull, face, slope, thick_end = wedge(P)
    win = fillet(hull, 1.2, 2)
    part(r, P, "cheese").poly(win, "$cheese")
    r.poly(clip(slope, win), "$cheese.light", stroke="none")
    r.poly(clip(thick_end, win), "$cheese.shade", stroke="none")
    x, y = face[0]
    n, h = P["ch"][:2]
    for u, v, k in ((0.74, 0.42, 0.13), (0.45, 0.18, 0.09), (0.88, 0.14, 0.07)):
        r.ellipse(x + n * u, y - h * v, h * k, h * k * 0.92, "$cheese.shade", stroke="none")
    wires(r, P)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky soft board, fat wires and a plump piece of cheese",
        "simple": "a cut-card board with straight wires and a faceted cheese wedge",
        "professional": "a thin board at real ratios, slim wires, wound coils and a brass bait plate"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Mouse trap", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P)
    part(r, P, "bait")
    # a state blend turns the short way round: 178, not 180, so the bar always swings over the top (both ways) and
    # the thrown rod flips up and out over the board's left end, still hooked in its staple
    still = {"bar_r": 0, "bar_l": 0, "cross": 0, "rod": 0}
    r.on("cheese", "gone")
    r.draw()
    r.state("set", {**still, "cheese": {"swap": "plain"}})
    r.state("sprung", {"bar_r": SWING, "bar_l": SWING, "cross": -SWING, "rod": -SWING, "cheese": {"swap": "plain"}})
    r.state("empty", {**still, "cheese": {"swap": "gone"}})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(WIDTH_CM * (y1 - y0) / (x1 - x0), 1), "w": WIDTH_CM, "d": 5.0}, **META)
    r.data["description"] = (f"{style.capitalize()} wooden snap mouse trap with a piece of cheese on the bait plate, "
                             f"seen from its long side: {LOOK[style]}. States: set (the bar held back by the rod), "
                             "sprung (the bar snapped over to the bait, the rod thrown off to the left), empty (still "
                             "set, the cheese gone). Another bait goes on part bait.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "mouse_trap"),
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
        sheet.save(os.path.join(a.out, f"mouse_trap-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
