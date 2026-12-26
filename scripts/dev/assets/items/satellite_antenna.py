#!/usr/bin/env python3
""""satellite antenna" in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the mount, a foot and a pole) + dish (the reflector, pivot at its back on the pole top:
  states tilt it) + feed (the feed arm and the receiver head at the focus, another material) + piece_1-3 (signal
  arcs beamed out past the feed, drawn only in the "on" state: ``ripple`` bobs them in turn), the same in every
  style;
- ``PROPS``: proportions per style (dish size and depth, tilt, feed, pole, foot, arcs);
- ``draw_<style>(r, J, P)``: that style's own construction (rounded one soft bowl hull on a pill pole and a dome
  foot, simple faceted bowl with chord shades on a straight pole and a block foot, professional real-ratio dish
  with feed struts, a gloss streak and a tripod);
- ``build(style)``: skeleton + drawing + metadata + the side view + states (on = signal arcs, off = quiet, stowed =
  the dish tilted down).

    python scripts/dev/assets/items/satellite_antenna.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/satellite_antenna.py --style simple --save

Drawn side: the dish faces up and right, its inner face a little towards the viewer (the bowl reads), the mount
on the left under the dish's back. Rig coords: y down, ground at y 0; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, even, fillet, shade_split, thick  # noqa: E402

DISH_CM = 80
META = dict(id="satellite_antenna", name="satellite antenna", emoji="1F4E1", group="objects", subgroup="science",
            tags=["satellite", "antenna", "dish", "satellite dish", "receiver", "signal", "broadcast", "space",
                  "communication", "radar"],
            kind="object", template="object_rigid", drawn="side", main="dish", tier=1,
            aliases=["satellite dish", "dish antenna", "parabolic antenna"])

SKELETON = {"body": (None, 0, "body"), "dish": ("body", 1, None), "feed": ("dish", 2, None),
            "piece_1": ("dish", 3, None), "piece_2": ("dish", 3, None), "piece_3": ("dish", 3, None)}

PROPS = {
    "rounded": {"a": 60, "b": 19, "dp": 22, "TH": 36, "FL": 50, "fw": 9, "HL": 11, "HR": 9.5, "PH": 82, "pw": 8,
                "FW": 74, "FH": 20, "arc_w": 8, "arc_r": 18, "arc_s": 17, "arc_a": 38},
    "simple": {"a": 60, "b": 17, "dp": 20, "TH": 36, "FL": 52, "fw": 7, "HL": 10, "HR": 8, "PH": 84, "pw": 6.5,
               "FW": 70, "FH": 16, "arc_w": 7, "arc_r": 17, "arc_s": 16, "arc_a": 40},
    "professional": {"a": 62, "b": 15, "dp": 18, "TH": 36, "FL": 56, "fw": 4, "HL": 9, "HR": 6, "PH": 88, "pw": 4,
                     "FW": 78, "FH": 10, "arc_w": 4.5, "arc_r": 15, "arc_s": 14, "arc_a": 40},
}


def axes(P):
    """u = the dish axis (up and right), v = across the rim (down and right)."""
    t = math.radians(P["TH"])
    return (math.cos(t), -math.sin(t)), (math.sin(t), math.cos(t))


def pivot(P):
    """The dish's back on the pole top."""
    return 0.0, -P["PH"]


def centre(P):
    """The dish face centre (the rim ellipse's centre)."""
    (ux, uy), _ = axes(P)
    bx, by = pivot(P)
    k = P["b"] + P["dp"]
    return bx + k * ux, by + k * uy


def at(P, s, t):
    """The point s along v and t along u from the face centre."""
    (ux, uy), (vx, vy) = axes(P)
    cx, cy = centre(P)
    return [cx + s * vx + t * ux, cy + s * vy + t * uy]


def rim(P, n=40):
    """The rim ellipse (the inner face), closed."""
    return [at(P, P["a"] * math.cos(2 * math.pi * i / n), P["b"] * math.sin(2 * math.pi * i / n)) for i in range(n)]


def hull(P, n=20):
    """Back bulge (the shell, behind the rim) + the rim's front half: the dish's outline."""
    back = [at(P, P["a"] * math.cos(math.pi * i / n), -(P["b"] + P["dp"]) * math.sin(math.pi * i / n))
            for i in range(n + 1)]
    front = [at(P, P["a"] * math.cos(math.pi - math.pi * i / n), P["b"] * math.sin(math.pi - math.pi * i / n))
             for i in range(1, n)]
    return back + front


def focus(P):
    return at(P, 0, P["FL"])


def arc_line(P, k, n=9):
    """Signal arc k (1-3): bulging out along the axis past the receiver head."""
    fx, fy = at(P, 0, P["FL"] + P["HL"])
    rad = P["arc_r"] + (k - 1) * P["arc_s"]
    a = P["arc_a"] * (1 - 0.1 * (k - 1))
    phi = -P["TH"]
    return [(fx + rad * math.cos(math.radians(phi - a + 2 * a * i / (n - 1))),
             fy + rad * math.sin(math.radians(phi - a + 2 * a * i / (n - 1)))) for i in range(n)]


def joints(P):
    j = {"body": (0.0, -P["PH"] / 2), "dish": pivot(P), "feed": tuple(centre(P))}
    for k in (1, 2, 3):
        pts = arc_line(P, k)
        j[f"piece_{k}"] = pts[len(pts) // 2]
    return j


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def head_pts(P, back, front, half):
    """A box along the axis: back / front distances from the face centre, half width."""
    return [at(P, -half, back), at(P, -half, front), at(P, half, front), at(P, half, back)]


def head_shade(P, inset, outer):
    """The receiver head's underside strip (down-right of the axis), inset from both ends."""
    b, f = P["FL"] - P["HL"] + inset, P["FL"] + P["HL"] - inset
    return [at(P, P["HR"] * 0.2, b), at(P, P["HR"] * 0.2, f), at(P, outer, f), at(P, outer, b)]


def arcs(r, J, P, one):
    """The three signal arcs, each its own part (ripple bobs them in turn), drawn only in drawing "wave"."""
    for k in (1, 2, 3):
        part(r, J, f"piece_{k}")
        r.draw("wave")
        one(arc_line(P, k))
        r.draw()


def draw_rounded(r, J, P):
    part(r, J, "body")
    bx, by = pivot(P)
    r.poly(even(fillet([[-P["FW"] / 2, 0], [-P["FW"] * 0.3, -P["FH"]], [P["FW"] * 0.3, -P["FH"]],
                        [P["FW"] / 2, 0]], [6, 12, 12, 6], 6), 3), "$pole", smooth=True)
    r.capsule([bx, -P["FH"] + 4], [bx, by + 4], P["pw"], P["pw"], fill="$pole")
    r.circle(bx, by + 2, P["pw"] + 3, "$pole")
    part(r, J, "dish")
    r.poly(even(hull(P), 3), "$dish.shade", smooth=True)
    face = rim(P)
    r.poly(face, "$dish", stroke="none", smooth=True)
    cx, cy = centre(P)
    r.poly(crescent(cx, cy, P["a"] - 4, P["b"] - 4, 160, 300, P["b"] * 0.55, rotate=-P["TH"] + 90),
           "$dish.shade", stroke="none")
    part(r, J, "feed")
    hx0 = at(P, 0, P["FL"] - P["HL"])
    r.capsule(at(P, 0, 2), hx0, P["fw"] / 2, P["fw"] / 2 * 0.8, fill="$metal")
    r.capsule(hx0, at(P, 0, P["FL"] + P["HL"]), P["HR"], P["HR"] * 0.85, fill="$head")
    arcs(r, J, P, lambda pts: r.poly(even(thick(pts, P["arc_w"]), 3), "$signal", smooth=True))


def draw_simple(r, J, P):
    part(r, J, "body")
    bx, by = pivot(P)
    foot = fillet([[-P["FW"] / 2, 0], [-P["FW"] * 0.32, -P["FH"]], [P["FW"] * 0.32, -P["FH"]], [P["FW"] / 2, 0]],
                  3, 2)
    r.poly(foot, "$pole")
    _, dark = shade_split(foot, [P["FW"] * 0.05, 1], [P["FW"] * 0.5, -P["FH"] * 0.6], least=4)
    if dark:
        r.poly(dark, "$pole.shade", stroke="none")
    pole = [[bx - P["pw"], -P["FH"] + 2], [bx - P["pw"] * 0.8, by + 2], [bx + P["pw"] * 0.8, by + 2],
            [bx + P["pw"], -P["FH"] + 2]]
    r.poly(pole, "$pole")
    r.poly(box(bx + P["pw"] * 0.1, by + 6, bx + P["pw"] * 0.85, -P["FH"] - 1), "$pole.shade", stroke="none")
    part(r, J, "dish")
    r.poly(hull(P, 6), "$dish.shade")
    face = rim(P, 12)
    r.poly(face, "$dish", stroke="none")
    lit, _ = shade_split(face, at(P, -P["a"] * 0.55, P["b"] + 2), at(P, P["a"] * 0.2, -P["b"] - 2), least=4)
    if lit:
        r.poly(lit, "$dish.shade", stroke="none")
    part(r, J, "feed")
    r.poly(head_pts(P, 2, P["FL"] - P["HL"] + 1, P["fw"] / 2), "$metal")
    head = head_pts(P, P["FL"] - P["HL"], P["FL"] + P["HL"], P["HR"])
    r.poly(head, "$head")
    r.poly(head_shade(P, 2, P["HR"] - 1.5), "$head.shade", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(thick(pts[::2], P["arc_w"], join="mitre", cap="butt"), "$signal"))


def draw_professional(r, J, P):
    part(r, J, "body")
    bx, by = pivot(P)
    for sx in (-1, 1):
        r.poly([[bx + sx * 2.5, -P["FH"] - 26], [bx + sx * P["FW"] / 2 + sx * 1.5, 0],
                [bx + sx * P["FW"] / 2 - sx * 4.5, 0], [bx - sx * 0.5, -P["FH"] - 26]], "$pole")
    r.poly(fillet(box(bx - 14, -P["FH"] - 30, bx + 14, -P["FH"] - 22), 2, 2), "$metal")
    r.poly(box(bx - P["pw"], by + 2, bx + P["pw"], -P["FH"] - 28), "$pole")
    r.poly(box(bx + P["pw"] * 0.15, by + 6, bx + P["pw"] - 0.8, -P["FH"] - 30), "$pole.shade", stroke="none")
    r.poly(fillet(box(bx - 7, by - 2, bx + 7, by + 12), 2, 2), "$metal")
    part(r, J, "dish")
    r.poly(even(hull(P), 2), "$dish.shade")
    face = rim(P, 48)
    r.poly(face, "$dish")
    cx, cy = centre(P)
    r.poly(crescent(cx, cy, P["a"] - 2, P["b"] - 2, 165, 300, P["b"] * 0.6, rotate=-P["TH"] + 90),
           "$dish.shade", stroke="none")
    r.poly(thick([at(P, P["a"] * 0.25, P["b"] * 0.55), at(P, P["a"] * 0.62, P["b"] * 0.35)], 3.2),
           "$dish.light", stroke="none")
    part(r, J, "feed")
    hx0 = at(P, 0, P["FL"] - P["HL"])
    r.capsule(at(P, 0, 1), hx0, P["fw"] / 2, P["fw"] / 2 * 0.8, fill="$metal")
    for s in (-1, 1):
        r.capsule(at(P, s * P["a"] * 0.82, P["b"] * 0.1), at(P, s * P["HR"] * 0.6, P["FL"] - P["HL"] + 2),
                  1.4, 1.2, fill="$metal")
    r.poly(fillet(head_pts(P, P["FL"] - P["HL"], P["FL"] + P["HL"], P["HR"]), 2, 2), "$head")
    r.poly(head_shade(P, 1.5, P["HR"] - 1), "$head.shade", stroke="none")
    arcs(r, J, P, lambda pts: r.poly(thick(pts, P["arc_w"]), "$signal"))


COLOURS = {
    "rounded": {"dish": "#eef2f7", "pole": "#9aa3ad", "metal": "#b8c4d2", "head": "#6b7380", "signal": "#3d8bff",
                "line": "#2f3a48"},
    "simple": {"dish": "#e9eef4", "pole": "#9aa3ad", "metal": "#b8c4d2", "head": "#6b7380", "signal": "#3d8bff",
               "line": "#4a5260"},
    "professional": {"dish": "#eceff2", "pole": "#9b9ea3", "metal": "#c4cad1", "head": "#6b717b",
                     "signal": "#3a7cc4", "line": "#3a3f47"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the satellite antenna: the shared skeleton and metadata, that style's drawing, view, states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Satellite antenna", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    bx0, by0, bx1, by1 = bounds(r.shapes())
    k = DISH_CM / (2 * P["a"])
    meta = dict(META)
    meta["size_cm"] = {"h": round((by1 - by0) * k, 1), "w": round((bx1 - bx0) * k, 1), "d": DISH_CM}
    r.asset(style=style, **meta)
    r.view("side", {})
    on = {f"piece_{i}": {"swap": "wave"} for i in (1, 2, 3)}
    off = {f"piece_{i}": {"swap": "plain"} for i in (1, 2, 3)}
    r.state("on", {"dish": {"rotate": 0}, **on})
    r.state("off", {"dish": {"rotate": 0}, **off})
    r.state("stowed", {"dish": {"rotate": 24}, **off})
    r.data["description"] = (f"{style.capitalize()} satellite antenna: a white dish on a grey mount, facing up and "
                             "right with a feed arm and a receiver head at its focus; states on (three blue signal "
                             "arcs beam out past the head; the ripple clip bobs them in turn), off (quiet) and "
                             "stowed (the dish tilted down on its pivot, the dish part).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "satellite_antenna"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"satellite_antenna-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
