#!/usr/bin/env python3
"""The canoe in every style (rounded, simple, professional) from ONE shared structure (asset prompt,
Manual/Agent/Guides/Making assets): SKELETON + each style's own draw_<style>(r, J, P) + build(style), as
items/balloon.py. Only the skeleton (part ids, parents, z), joint names and metadata are shared; every style
builds its own shapes.

    python scripts/dev/assets/items/canoe.py                        # every style: check sheets (no save)
    python scripts/dev/assets/items/canoe.py --style simple --save  # check, and save when the self-check is clear

An open canoe afloat, side view facing right, seen from a little above: a long low hull with upswept pointed ends
(bow right, stern left), the inside of the far wall showing as a shade band over the near gunwale, a wood trim
along the near gunwale, two wood seats across the opening, a wood paddle leaning across the near side with its
blade dipped in the water, a blue wave line along the waterline in front of the keel.

Parts (template object_rigid, water craft: no ground shadow, the built-in sail clip):
  body   the hull; root joint at the waterline (sail bobs and rocks the whole canoe about it).
  prop   the paddle, pivot where the shaft crosses the gunwale (sail sways it).
  wave   std leaf: the wave line (sail keeps it level and rolls it by).
  deck   drawing-less spot on the floor amidships (a paddler attaches here: attach {"to": id, "part": "deck"}).
Colour variants recolour the hull: green, orange, yellow, wood (varnished brown).
Rig coords face right, y down, the wave line's lowest point on y 0, x 0 at the hull's middle.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split, even, fillet, ribbon, thick  # noqa: E402

META = dict(id="canoe", name="canoe", emoji="1F6F6", group="travel_places", subgroup="transport-water",
            tags=["canoe", "boat", "paddle", "water", "lake", "river", "transport"], kind="vehicle",
            template="object_rigid", drawn="side", main="hull", tier=1, aliases=["kayak", "paddle boat"])

SKELETON = {"body": (None, 0, "body"), "prop": ("body", 3, "prop"), "wave": ("body", 5, "leaf"),
            "deck": ("body", 1, None)}

PROPS = {
    "rounded": {"L": 158, "keel": -7, "rim": -50, "tip": -84, "e": 15, "pb": 3.2, "pt": 3.6, "trim": 8,
                "seat": 11, "grip": (-96, -128), "blade": (-30, -6), "sw": 9, "bw": 12, "bl": 40, "wv": 10,
                "amp": 3.0},
    "simple": {"L": 162, "keel": -7, "rim": -46, "tip": -78, "e": 13, "pb": 3.0, "pt": 3.4, "trim": 9,
               "seat": 10, "grip": (-98, -124), "blade": (-32, -6), "sw": 7, "bw": 10, "bl": 40, "wv": 8,
               "amp": 3.0},
    "professional": {"L": 156, "keel": -7, "rim": -40, "tip": -68, "e": 8, "pb": 3.6, "pt": 3.8, "trim": 5,
                     "seat": 9, "grip": (-100, -124), "blade": (-36, -6), "sw": 5, "bw": 8, "bl": 38, "wv": 6,
                     "amp": 2.5},
}
SIZE = {"h": 190, "w": 500}


def y_near(P, x):
    return P["rim"] + (P["tip"] - P["rim"]) * (abs(x) / P["L"]) ** P["pt"]


def y_far(P, x):
    return y_near(P, x) - P["e"] * max(0.0, 1 - (x / P["L"]) ** 2)


def y_bot(P, x):
    return P["keel"] + (P["tip"] - P["keel"]) * (abs(x) / P["L"]) ** P["pb"]


def xs(L, n, k=1.0):
    """n + 1 x positions from -k L to k L, denser towards the ends (the tips curve fastest)."""
    return [k * L * math.sin(math.pi * (i / n - 0.5)) for i in range(n + 1)]


def hull_outline(P, n=40):
    top = [(x, y_far(P, x)) for x in xs(P["L"], n)]
    bot = [(x, y_bot(P, x)) for x in reversed(xs(P["L"], n))][1:-1]
    return [(round(x, 2), round(y, 2)) for x, y in top + bot]


def inside(P, n=30, k=0.97):
    """The far wall's inside: between the far gunwale (above) and the near gunwale."""
    top = [(x, y_far(P, x)) for x in xs(P["L"], n, k)]
    low = [(x, y_near(P, x)) for x in reversed(xs(P["L"], n, k))]
    return [(round(x, 2), round(y, 2)) for x, y in top + low]


def trim_band(P, n=30, k=0.95):
    """The near gunwale's wood trim: a band under the near gunwale line, tapering at the ends."""
    w = P["trim"]
    top = [(x, y_near(P, x)) for x in xs(P["L"], n, k)]
    low = [(x, y_near(P, x) + w * (0.55 + 0.45 * (1 - (x / (k * P["L"])) ** 2))) for x in reversed(xs(P["L"], n, k))]
    return [(round(x, 2), round(y, 2)) for x, y in top + low]


def seat(P, sx):
    """A seat across the opening, seen from a little above: a short slanted bar from the near to the far gunwale."""
    w = P["seat"] / 2
    return [(sx - w, y_near(P, sx) + 3), (sx + w, y_near(P, sx) + 3), (sx + w + 3, y_far(P, sx) + 1.5),
            (sx - w + 3, y_far(P, sx) + 1.5)]


def wave_centre(P, step, k=1.1):
    L, amp, wv = P["L"], P["amp"], P["wv"]
    pts = []
    x = -k * L
    while x <= k * L + 1e-6:
        pts.append((round(x, 2), round(-wv / 2 - amp * (1 + math.sin(2 * math.pi * 1.5 * x / L + 0.5)) / 2, 2)))
        x += step
    return pts


def paddle_axis(P):
    (gx, gy), (bx, by) = P["grip"], P["blade"]
    d = math.hypot(bx - gx, by - gy)
    return (gx, gy), ((bx - gx) / d, (by - gy) / d), d


def joints(P):
    (gx, gy), (ux, uy), _ = paddle_axis(P)
    t = (P["rim"] - gy) / uy
    return {"body": (0, (P["keel"] - P["wv"] / 2) / 2 - 4), "prop": (round(gx + ux * t, 2), round(P["rim"], 2)),
            "wave": (0, -P["wv"] / 2), "deck": (0, round(P["keel"] + (P["rim"] - P["keel"]) * 0.3, 2))}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


NONE = {"stroke": "none"}


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(fillet(hull_outline(P), 10), 3), "$hull", smooth=True)
    r.poly(even(fillet(inside(P), 5), 3), "$hull.shade", smooth=True, **NONE)
    for sx in (-0.42 * P["L"], 0.4 * P["L"]):
        r.poly(even(fillet(seat(P, sx), 3), 2), "$wood", smooth=True, **NONE)
    r.poly(even(fillet(trim_band(P), 3), 3), "$wood", smooth=True, **NONE)
    part(r, J, "deck")
    part(r, J, "prop")
    (gx, gy), (ux, uy), d = paddle_axis(P)
    bl, bw, sw = P["bl"], P["bw"], P["sw"]
    r.capsule((gx, gy + 3), (gx + ux * (d - bl * 0.6), gy + uy * (d - bl * 0.6)), sw / 2, sw / 2, "$paddle")
    r.capsule((gx + 10 * uy, gy - 10 * ux), (gx - 10 * uy, gy + 10 * ux), sw / 2 + 1, sw / 2 + 1, "$paddle")
    cx, cy = gx + ux * (d - bl / 2), gy + uy * (d - bl / 2)
    r.ellipse(cx, cy, bw, bl / 2, "$paddle", rotate=-math.degrees(math.atan2(ux, uy)))
    part(r, J, "wave")
    r.poly(even(thick(wave_centre(P, 4), P["wv"]), 3), "$water", smooth=True)


def draw_simple(r, J, P):
    part(r, J, "body")
    L = P["L"]
    facets = [(x, y_far(P, x)) for x in xs(L, 8)] + [(x, y_bot(P, x)) for x in reversed(xs(L, 8))][1:-1]
    hull = fillet(facets, [2.5 if abs(x) > L * 0.99 else 3 for x, _ in facets], n=2)
    r.poly(hull, "$hull")
    _, dark = chord_split(hull, (-0.15 * L, P["keel"] + 4), (L * 1.05, P["rim"] - 4), least=6)
    if dark:
        r.poly(dark, "$hull.shade", **NONE)
    band = [(x, y_far(P, x)) for x in xs(L, 8, 0.97)] + [(x, y_near(P, x)) for x in reversed(xs(L, 8, 0.97))]
    r.poly(band, "$hull.shade", **NONE)
    for sx in (-0.42 * L, 0.4 * L):
        r.poly(seat(P, sx), "$wood", **NONE)
    trim = [(x, y_near(P, x)) for x in xs(L, 8, 0.95)] + \
           [(x, y_near(P, x) + P["trim"]) for x in reversed(xs(L, 8, 0.95))]
    r.poly(trim, "$wood", **NONE)
    part(r, J, "deck")
    part(r, J, "prop")
    (gx, gy), (ux, uy), d = paddle_axis(P)
    bl, bw, sw = P["bl"], P["bw"], P["sw"]
    nx, ny = -uy, ux

    def at(t, s):
        return (round(gx + ux * t + nx * s, 2), round(gy + uy * t + ny * s, 2))
    r.poly([at(2, -sw / 2), at(2, sw / 2), at(d - bl + 4, sw / 2), at(d - bl + 4, -sw / 2)], "$paddle")
    r.poly(fillet([at(-3, -9), at(-3, 9), at(5, 9), at(5, -9)], 1.5, n=2), "$paddle")
    r.poly(fillet([at(d - bl, -sw / 2), at(d - bl + 8, bw), at(d - 4, bw), at(d, bw * 0.4), at(d, -bw * 0.4),
                   at(d - 4, -bw), at(d - bl + 8, -bw)], 1.5, n=2), "$paddle")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, P["L"] / 6), P["wv"], join="mitre", cap="butt"), "$water")


def draw_professional(r, J, P):
    part(r, J, "body")
    L = P["L"]
    r.poly(even(fillet(hull_outline(P, 60), 3), 2.5), "$hull", smooth=True)
    keel = [(x, y_bot(P, x) - 1) for x in xs(L, 30, 0.9)] + \
           [(x, y_bot(P, x) - 1 - 8 * (1 - (x / (0.9 * L)) ** 2)) for x in reversed(xs(L, 30, 0.9))]
    r.poly(keel, "$hull.shade", smooth=True, **NONE)
    r.poly(inside(P, 40), "$hull.shade", smooth=True, **NONE)
    for sx in (-0.42 * L, 0.4 * L):
        r.poly(seat(P, sx), "$wood")
    r.poly(trim_band(P, 40), "$wood", smooth=True)
    gloss = [(x, y_near(P, x) + P["trim"] + 5) for x in [-0.72 * L + i * 0.05 * L for i in range(10)]]
    r.poly(ribbon(gloss, 2.2, 3.6, tip=4), "$hull.light", smooth=True, **NONE)
    part(r, J, "deck")
    part(r, J, "prop")
    (gx, gy), (ux, uy), d = paddle_axis(P)
    bl, bw, sw = P["bl"], P["bw"], P["sw"]
    nx, ny = -uy, ux

    def at(t, s):
        return (round(gx + ux * t + nx * s, 2), round(gy + uy * t + ny * s, 2))
    r.poly(fillet([at(1, -sw / 2), at(1, sw / 2), at(d - bl + 6, sw / 2), at(d - bl + 6, -sw / 2)], 1.5), "$paddle")
    r.poly(even(fillet([at(-3, -7), at(-3, 7), at(4, 4), at(4, -4)], 2.5), 1.5), "$paddle", smooth=True)
    blade = [at(d - bl, -sw / 2), at(d - bl + 10, -bw), at(d - 6, -bw), at(d, -bw * 0.5), at(d, bw * 0.5),
             at(d - 6, bw), at(d - bl + 10, bw), at(d - bl, sw / 2)]
    r.poly(even(fillet(blade, 3), 2), "$paddle", smooth=True)
    r.poly([at(d - bl + 12, 0.5), at(d - bl + 12, bw - 2), at(d - 7, bw - 2), at(d - 3, bw * 0.4), at(d - 3, 0.5)],
           "$paddle.shade", **NONE)
    part(r, J, "wave")
    r.poly(even(thick(wave_centre(P, 3), P["wv"]), 2.5), "$water", smooth=True)


COLOURS = {
    "rounded": {"hull": "#e8443a", "wood": "#c98a4b", "paddle": "#e0a35c", "water": "#3d8bff", "line": "#5a1410"},
    "simple": {"hull": "#e8443a", "wood": "#c98a4b", "paddle": "#e0a35c", "water": "#3d8bff", "line": "#8e2a22"},
    "professional": {"hull": "#c94a3f", "wood": "#975f3c", "paddle": "#cf9f6e", "water": "#3a7cc4",
                     "line": "#521e19"},
}
VARIANTS = {
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"), "professional": ("#4e9a58", "#1f3e23")},
    "orange": {"rounded": ("#ff7a2e", "#5a2a10"), "simple": ("#ff9a2e", "#9a4a14"), "professional": ("#d9843a", "#56341a")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"), "professional": ("#e2b843", "#5a4518")},
    "wood": {"rounded": ("#c98a4b", "#4a2a12"), "simple": ("#c98a4b", "#6b4422"), "professional": ("#b07a4a", "#3c2616")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky hull with fat rounded tips and a chunky pill paddle",
        "simple": "a cut-card hull of straight facets with a straight-chord shade and a T-grip paddle",
        "professional": "a real-ratio smooth hull with fine upswept stems, a keel shade, a gloss streak and a slim "
                        "paddle"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Canoe", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"hull": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} red open canoe afloat, side view facing right: {LOOK[style]}; "
                             "wood gunwale trim and seats, a paddle leaning across the near side with its blade in "
                             "the water, a blue wave line; sail = bobs and rocks, the paddle sways, the wave rolls "
                             "by; part deck = where a paddler sits; colour variants "
                             f"{', '.join(VARIANTS)}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "canoe"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"canoe-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
