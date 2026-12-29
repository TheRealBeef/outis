#!/usr/bin/env python3
"""Oil drum in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the steel drum with its rims, two rolling hoops, lid, bung and label), top (a drawing-less
  spot on the lid, for whatever stands or sits on it) and spill (state-only oil: the run from the bung and its pool);
- ``PROPS``: proportions per style (wall, hoops, lid ellipse, label);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view, states (upright, tipped, spilled) + colour variants.

    python scripts/dev/assets/items/oil_drum.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/oil_drum.py --style simple --save

Side view from a little above, so the lid shows. Rig coords: y down, ground at y 0, x 0 under the centre; light from
the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, _shape_pts, clip, even, fillet, in_px, shade_split, soft, spline, thick  # noqa: E402

META = dict(id="oil_drum", name="oil drum", emoji="1F6E2 FE0F", group="travel_places", subgroup="transport-ground",
            tags=["oil", "drum", "barrel", "petroleum", "crude", "fuel", "steel", "industry", "spill", "container"],
            kind="object", template="object_rigid", drawn="side", main="steel", tier=2,
            aliases=["oil barrel", "barrel of oil", "steel drum", "fuel drum"], size_cm={"h": 88, "w": 60})

SKELETON = {"body": (None, 0, "body"), "top": ("body", 1, None), "spill": ("body", 2, None)}

# h: drawn height; w: wall half width; ry: how open the lid and the front curves are; out: how far rims and hoops
# stand out; rim: height of the end rims; hoop: [side heights], their height; label: half width, height; bung: x, rx, ry
PROPS = {
    "rounded": {"h": 170, "w": 54, "ry": 15, "out": 5, "rim": 11, "hoops": (-114, -56), "hoop": 13,
                "label": (26, 40), "bung": (27, 9, 4.5)},
    "simple": {"h": 174, "w": 54, "ry": 14, "out": 5, "rim": 10, "hoops": (-123, -51), "hoop": 11,
               "label": (26, 46), "bung": (28, 9, 4.5)},
    "professional": {"h": 176, "w": 56, "ry": 12, "out": 3.4, "rim": 6, "hoops": (-118, -58), "hoop": 8,
                     "label": (24, 41), "bung": (32, 7, 2.6)},
}


def joints(P):
    """The body turns about its centre, so the ground shadow stays under the lying drum."""
    return {"body": (0.0, -P["h"] / 2), "top": (0.0, P["ry"] - P["h"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(pts):
    return [(-x, y) for x, y in pts]


def front(P, x, y):
    """The height on the drum's front at x of a level ring whose ends sit at height y."""
    return y + P["ry"] * math.sqrt(max(0.0, 1 - (x / P["w"]) ** 2))


def level(P, x0, x1, y0, y1, n=20):
    """A patch on the curved front between two level rings (a hoop, a label, a shade strip)."""
    xs = [x0 + (x1 - x0) * i / n for i in range(n + 1)]
    return [(x, front(P, x, y0)) for x in xs] + [(x, front(P, x, y1)) for x in xs[::-1]]


def wall_ends(P):
    """Side heights where the wall starts (the lid's widest line) and ends (the base)."""
    return P["ry"] - P["h"], -P["ry"]


def side(P):
    """The right edge from the lid down: rim, wall with the two hoops standing out, rim."""
    w, d, t = P["w"], P["out"], P["hoop"] / 2
    y0, y1 = wall_ends(P)
    pts = [(w + d, y0), (w + d, y0 + P["rim"] * 0.75), (w, y0 + P["rim"] * 1.2)]
    for y in P["hoops"]:
        pts += [(w, y - t), (w + d, y - t * 0.4), (w + d, y + t * 0.4), (w, y + t)]
    return pts + [(w, y1 - P["rim"] * 1.2), (w + d, y1 - P["rim"] * 0.75), (w + d, y1)]


def arc(P, cy, n, sign, w):
    """Half an ellipse from the right end to the left one (sign 1 = the front, -1 = the back), ends left out."""
    return [(w * math.cos(math.pi * i / n), cy + sign * P["ry"] * math.sin(math.pi * i / n)) for i in range(1, n)]


def hull(P, n):
    w = P["w"] + P["out"]
    y0, y1 = wall_ends(P)
    right = side(P)
    return right + arc(P, y1, n, 1, w) + mirror(right[::-1]) + arc(P, y0, n, -1, w)[::-1]


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)),
             cy + ry * math.sin(math.radians(rot + 360.0 * i / n))) for i in range(n)]


def drop(cx, cy, w, h):
    """An oil drop, point up, h high and 2 w wide, centred on (cx, cy)."""
    top, low = cy - h / 2, cy + h / 2
    right = spline([(cx, top), (cx + w * 0.5, top + h * 0.3), (cx + w, low - w * 1.05), (cx + w * 0.72, low - w * 0.28),
                    (cx, low)], per=6, closed=False)
    return right + [(2 * cx - x, y) for x, y in right[1:-1][::-1]]


def label_box(P):
    hw, lh = P["label"]
    mid = sum(P["hoops"]) / 2
    return hw, mid - lh / 2, mid + lh / 2


def draw_rounded(r, J, P):
    w = P["w"]
    y0, y1 = wall_ends(P)
    part(r, J, "body")
    r.poly(even(fillet(hull(P, 20), 5), 3), "$steel", smooth=True)
    n, a, b = 24, y0 + 6, y1 - 3
    inner = [(w - 1 - w * 0.34 * math.sin(math.pi * i / n) ** 0.5, a + (b - a) * i / n) for i in range(n + 1)]
    r.poly([(w - 1, a), (w - 1, b)] + [(x, front(P, x, y)) for x, y in inner[::-1]], "$steel.shade", stroke="none")
    for y in P["hoops"]:
        r.poly(level(P, -w + 1, w - 1, y + 1, y + P["hoop"] * 0.5 + 1), "$steel.shade", stroke="none")
    r.ellipse(0, y0, w - 3, P["ry"] - 4, "$lid", stroke="none")
    bx, rx, ry = P["bung"]
    r.ellipse(bx, y0 + 1, rx, ry, "$oil", stroke="none")
    hw, ly0, ly1 = label_box(P)
    r.poly(even(fillet(level(P, -hw, hw, ly0, ly1, 4), 11), 3), "$label", smooth=True, stroke="none")
    r.poly(drop(0, (ly0 + ly1) / 2 + P["ry"], 10, 29), "$oil", stroke="none")


def draw_simple(r, J, P):
    w = P["w"]
    y0, y1 = wall_ends(P)
    part(r, J, "body")
    body = hull(P, 5)
    r.poly(body, "$steel")

    def ring(ya, yb):
        """A level ring cut into the same straight facets as the drum's ends."""
        xs = [(w - 1) * math.cos(math.pi * i / 5) for i in range(6)]
        up = [(x, ya + P["ry"] * math.sin(math.pi * i / 5)) for i, x in enumerate(xs)]
        return up + [(x, y + yb - ya) for x, y in up[::-1]]
    wall = ring(y0 + 1, y1 - 2)
    cut = ((-w * 0.2, 4), (w + 8, y0 + 34))
    _, dark = shade_split(wall, *cut, least=5)
    if dark:
        r.poly(dark, "$steel.shade", stroke="none")
    for y in P["hoops"]:
        r.poly(ring(y, y + P["hoop"] * 0.5), "$hoop", stroke="none")
    r.poly(ngon(0, y0, w - 1, P["ry"] - 3.5, 10), "$lid", stroke="none")
    bx, rx, ry = P["bung"]
    r.poly(ngon(bx, y0 + 0.5, rx, ry, 8, 22.5), "$oil", stroke="none")
    hw, ly0, ly1 = label_box(P)
    ly0, ly1 = ly0 + P["ry"] * 0.95, ly1 + P["ry"] * 0.95
    r.poly([(-hw + 4, ly0), (hw - 4, ly0), (hw, ly0 + 4), (hw, ly1 - 4), (hw - 4, ly1), (-hw + 4, ly1),
            (-hw, ly1 - 4), (-hw, ly0 + 4)], "$label", stroke="none")
    m = (ly0 + ly1) / 2
    r.poly([(0, m - 17), (10, m + 1), (10, m + 9), (5, m + 15), (-5, m + 15), (-10, m + 9), (-10, m + 1)], "$oil",
           stroke="none")


def draw_professional(r, J, P):
    w = P["w"]
    y0, y1 = wall_ends(P)
    part(r, J, "body")
    body = hull(P, 28)
    r.poly(body, "$steel")
    r.poly(level(P, w * 0.66, w - 0.8, y0 + 1, y1 - 1.5), "$steel.shade", stroke="none")
    for y in (y0 + P["rim"] * 0.75, *P["hoops"], y1 - P["rim"] * 1.4):
        r.poly(level(P, -w + 0.6, w - 0.6, y + 1, y + P["hoop"] * 0.5 + 0.6), "$steel.shade", stroke="none")
    for y in P["hoops"]:
        r.poly(level(P, -w * 0.88, w * 0.3, y - P["hoop"] * 0.45, y - 0.6), "$steel.light", stroke="none")
    r.poly(ngon(0, y0 + 0.5, w - 1.5, P["ry"] - 2.6, 44), "$lid")
    r.poly(ngon(-14, y0 - 1.5, 24, 3.2, 28), "$lid.light", stroke="none")
    bx, rx, ry = P["bung"]
    r.poly(ngon(bx, y0 + 1, rx, ry, 22), "$oil", stroke="none")
    r.poly(ngon(-bx - 8, y0 + 1, 4, 1.8, 16), "$oil", stroke="none")
    gx = -w * 0.76
    hoops = P["hoops"]
    for a, b in ((y0 + 15, hoops[0] - 9), (hoops[0] + 10, hoops[1] - 9), (hoops[1] + 10, y1 - 17)):
        r.poly(fillet(level(P, gx - 2.6, gx + 2.6, a, b, 4), 1.6), "$steel.light", stroke="none")
    hw, ly0, ly1 = label_box(P)
    r.poly(level(P, -hw, hw, ly0, ly1), "$label")
    r.poly(drop(0, (ly0 + ly1) / 2 + P["ry"] - 0.4, 9.2, 31), "$oil", stroke="none")
    r.poly(thick(spline([(-5, -76.5), (-4.6, -72.5), (-2, -69.6)], per=5, closed=False), 2.2), "$oil.light",
           stroke="none")


def solid(r):
    return [q for p in r.data["parts"] if p["id"] == "body" for q in _shape_pts(p.get("shapes") or [])]


def turn(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return (c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


def draw_spill(r, J, P, style, lift):
    """The oil from the lying drum's bung down to the ground and out into a pool, drawn level about its spot on the
    ground (the state turns it back and moves it there). Returns that spot in the upright drum's frame and the
    one it moves from."""
    bx, rx, ry = P["bung"]
    lx, ly = turn((bx, wall_ends(P)[0]), J["body"], 90)
    ly += lift
    r.part("spill", [lx, 0], parent="body", z=SKELETON["spill"][1])
    r.draw("pool")
    t, h = {"rounded": (7.5, 13), "simple": (7, 12), "professional": (4.6, 8)}[style]
    x0, x1 = lx - 34, lx + 84
    if style == "simple":
        r.poly([(lx - 4, ly - 6), (lx + 6, ly - 6), (lx + 14, ly + 3), (lx + 17, -h), (x1 - 14, -h), (x1, -4),
                (x1 - 3, 0), (x0 + 3, 0), (x0, -4), (x0 + 10, -h + 2), (lx, -h + 1)], "$pool")
    else:
        top = [(lx - 3, ly - t), (lx + 4, ly - t), (lx + t + 5, ly + 3), (lx + t + 8, -h - 3), (lx + t + 20, -h),
               (x1 - 16, 1 - h), (x1, -h * 0.4), (x1 - 5, 0), (x0 + 4, 0), (x0, -h * 0.4), (x0 + 12, 2 - h),
               (lx - 1, -h)]
        r.poly(soft(top, 5 if style == "rounded" else 3.5, 60), "$pool", smooth=True)
    if style == "professional":
        r.poly(thick([(lx + 30, 2.7 - h), (lx + 60, 3 - h)], 2.2), "$pool.light", stroke="none")
    at = turn((lx, -lift), J["body"], -90)
    # where it starts from, so that halfway through a fall the growing pool already lies on the ground under the bung
    over = turn((bx, wall_ends(P)[0]), J["body"], 45)[0]
    half = turn((over, -lift / 2), J["body"], -45)
    return (at[0] - lx, at[1]), (2 * (half[0] - lx) - (at[0] - lx), 2 * half[1] - at[1])


COLOURS = {
    "rounded": {"steel": "#3d8bff", "lid": "#8fc0ff", "label": "#fff3dc", "oil": "#4a4f5a", "pool": "#575c68",
                "line": "#143468"},
    "simple": {"steel": "#3d8bff", "lid": "#8fc0ff", "hoop": "#245fc0", "label": "#fff3dc", "oil": "#4a4f5a",
               "pool": "#575c68", "line": "#1f4f9c"},
    "professional": {"steel": "#3a7cc4", "lid": "#6b9fd6", "label": "#f8efdc", "oil": "#454b57", "pool": "#575c68",
                     "line": "#1c3a60"},
}
VARIANTS = {
    "red": {"rounded": {"steel": "#e8443a", "lid": "#ff8f80", "line": "#5a1410"},
            "simple": {"steel": "#e8443a", "lid": "#ff8f80", "hoop": "#a92a22", "line": "#8f231c"},
            "professional": {"steel": "#c94a3f", "lid": "#dd8278", "line": "#5c211b"}},
    "green": {"rounded": {"steel": "#5cc46a", "lid": "#a5e3a4", "line": "#1f4a24"},
              "simple": {"steel": "#5cc46a", "lid": "#a5e3a4", "hoop": "#358a43", "line": "#2f7a3a"},
              "professional": {"steel": "#4e9a58", "lid": "#84bd8a", "line": "#1f3d23"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky toy drum with fat hoops",
        "simple": "a cut-card drum with straight facets and one straight-chord shade",
        "professional": "a real-ratio steel drum with pressed hoops, a hard shade strip and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Oil drum", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    part(r, J, "top")
    # rims and hoops stand out alike, so the drum rests level on them at a quarter turn (lid to the right)
    lift = round(-max(turn(q, J["body"], 90)[1] for q in solid(r)), 2)
    (dx, dy), _start = draw_spill(r, J, P, style, lift)
    r.asset(style=style, **META)
    r.view("side", {})
    down = {"rotate": 90, "y": in_px(lift)}
    # the pool grows out of nothing once the bung is low
    none = {"swap": "plain", "scale_x": 0.05, "scale_y": 0.05}
    pool = {"rotate": -90, "x": in_px(dx), "y": in_px(dy)}
    r.state("upright", {"body": {"rotate": 0, "y": 0}, "spill": {**pool, **none}})
    r.state("tipped", {"body": down, "spill": {**pool, **none}})
    r.state("spilled", {"body": down, "spill": {**pool, "swap": "pool", "scale_x": 1, "scale_y": 1,
                                                                "delay": 0.85}})
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.data["description"] = (f"{style.capitalize()} blue steel oil drum with two rolling hoops, a cream label with a "
                             f"black oil drop and a bung in the lid, side view from a little above: {LOOK[style]}. "
                             f"States upright, tipped (lying on its side, lid to the right) and spilled (lying, black "
                             f"oil running from the bung into a pool): play tipped, then spilled, for a fall and then "
                             f"the spill. Colour variants red and green. Part top = the spot on the lid where "
                             f"something stands or sits.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "oil_drum"),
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
        sheet.save(os.path.join(a.out, f"oil_drum-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
