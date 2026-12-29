#!/usr/bin/env python3
"""Satellite in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the foil box with its cap) + array_l / array_r (the inner solar panel and its yoke, pivot
  at the hinge on the body's side) + tip_l / tip_r (the outer panel, slides over the inner one) + dish (pivot at its
  neck) + feed (the horn at the dish's focus) + mast (the rod antenna on the cap) + piece_1-3 (signal arcs past the
  dish, drawn only in the "on" state: ``ripple`` bobs them in turn);
- ``PROPS``: proportions per style, in an upright frame that ``tilt`` turns (the arrays rise to the right);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states on / off / stowed (tips slid in, arrays folded up along
  the body). It floats: items row shadow none, motion drift.

    python scripts/dev/assets/items/satellite.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/satellite.py --style simple --save

Rig coords: y down, lowest point at y 0; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, in_px, shade_split, thick  # noqa: E402

SPAN_CM = 900
TILT = 24
META = dict(id="satellite", name="satellite", emoji="1F6F0 FE0F", group="travel_places", subgroup="transport-air",
            tags=["satellite", "space", "orbit", "spacecraft", "solar panel", "communication", "signal", "dish", "gps",
                  "probe"],
            kind="vehicle", template="object_rigid", drawn="side", main="panel", tier=2,
            aliases=["artificial satellite", "communications satellite", "space probe"])

SKELETON = {"body": (None, 0, "body"), "array_l": ("body", -3, None), "tip_l": ("array_l", -2, None),
            "array_r": ("body", -3, None), "tip_r": ("array_r", -2, None), "mast": ("body", -1, None),
            "dish": ("body", -1, None), "feed": ("dish", 1, None), "piece_1": ("body", 3, None),
            "piece_2": ("body", 3, None), "piece_3": ("body", 3, None)}

# W, H body box; cap its silver band; g yoke length, yw its width; L, PH one panel's length and width; hy the hinge's
# height; a, b, dp dish rim half width, rim half depth, bowl depth; neck; FL feed reach; mh mast height
PROPS = {
    "rounded": {"W": 50, "H": 60, "cap": 15, "g": 19, "yw": 13, "L": 38, "PH": 42, "hy": -7, "a": 26, "b": 9, "dp": 15,
                "neck": 9, "FL": 19, "fr": 6, "mh": 20, "mr": 7, "arc_w": 7.5, "arc_r": 17, "arc_s": 21, "arc_a": 36},
    "simple": {"W": 48, "H": 58, "cap": 13, "g": 9, "yw": 10, "L": 39, "PH": 42, "hy": 6, "a": 28, "b": 8, "dp": 14,
               "neck": 6, "FL": 19, "fr": 5, "mh": 20, "mr": 5.5, "arc_w": 6.5, "arc_r": 15, "arc_s": 16, "arc_a": 38},
    "professional": {"W": 38, "H": 52, "cap": 8, "g": 13, "yw": 4, "L": 42, "PH": 36, "hy": 5, "a": 26, "b": 7,
                     "dp": 11, "neck": 6, "FL": 19, "fr": 3.5, "mh": 22, "mr": 2.6, "arc_w": 4, "arc_r": 13,
                     "arc_s": 13, "arc_a": 38},
}
COLOURS = {
    "rounded": {"panel": "#3d8bff", "cell": "#9fd0ff", "foil": "#ffc93f", "metal": "#b8c4d2", "dish": "#f3f6fa",
                "head": "#7a8492", "signal": "#8fd0ff", "line": "#143468"},
    "simple": {"panel": "#3d8bff", "cell": "#93c5ff", "foil": "#ffc53a", "metal": "#b8c4d2", "dish": "#eef2f7",
               "head": "#747e8c", "signal": "#8fd0ff", "line": "#24569f"},
    "professional": {"panel": "#3a7cc4", "cell": "#a9c8e6", "foil": "#e2b843", "metal": "#c4cad1", "dish": "#eceff2",
                     "head": "#6b717b", "signal": "#7fb4e3", "line": "#1f3f66"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def tilt(x, y):
    """A point of the upright frame (origin at the body's middle) in rig coords."""
    c, s = math.cos(math.radians(TILT)), math.sin(math.radians(TILT))
    return [round(x * c + y * s, 2), round(-x * s + y * c, 2)]


def turn(pts):
    return [tilt(*p) for p in pts]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def span(P, k):
    """Start and end of panel k (0 inner, 1 outer) measured outwards from the body's middle."""
    a = P["W"] / 2 + P["g"] + k * P["L"]
    return a, a + P["L"]


def panel_box(P, sx, k, lap=0.0):
    a, b = span(P, k)
    x0, x1 = sorted((sx * (a - lap), sx * b))
    return x0, P["hy"] - P["PH"] / 2, x1, P["hy"] + P["PH"] / 2


def rim_y(P):
    """The dish rim's height (its ellipse centre)."""
    return P["H"] / 2 + P["neck"] + P["dp"]


def rim(P, n=40, k=1.0):
    return [[k * P["a"] * math.cos(2 * math.pi * i / n), rim_y(P) + k * P["b"] * math.sin(2 * math.pi * i / n)]
            for i in range(n)]


def hull(P, n=20):
    """The bowl's back (towards the body) and the rim's front half."""
    y, a, b, d = rim_y(P), P["a"], P["b"], P["dp"]
    back = [[-a * math.cos(math.pi * i / n), y - (d + 2) * math.sin(math.pi * i / n) ** 0.8] for i in range(n + 1)]
    front = [[a * math.cos(math.pi * i / n), y + b * math.sin(math.pi * i / n)] for i in range(1, n)]
    return back + front


def arc_line(P, k, n=9):
    y0 = rim_y(P) + P["FL"] + P["fr"]
    rad, a = P["arc_r"] + (k - 1) * P["arc_s"], P["arc_a"]
    return [[rad * math.sin(math.radians(a - 2 * a * i / (n - 1))),
             y0 + rad * math.cos(math.radians(a - 2 * a * i / (n - 1)))] for i in range(n)]


def joints(P):
    j = {"body": tilt(0, 0), "mast": tilt(-P["W"] * 0.2, -P["H"] / 2), "dish": tilt(0, P["H"] / 2),
         "feed": tilt(0, rim_y(P))}
    for sx, n in ((-1, "l"), (1, "r")):
        j[f"array_{n}"] = tilt(sx * P["W"] / 2, P["hy"])
        j[f"tip_{n}"] = tilt(sx * span(P, 1)[0], P["hy"])
    for k in (1, 2, 3):
        j[f"piece_{k}"] = tilt(*arc_line(P, k)[4])
    return j


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def arrays(r, J, P, yoke, panel):
    """Both arrays: the yoke and inner panel on the array part, the outer panel on the tip part."""
    for sx, n in ((-1, "l"), (1, "r")):
        part(r, J, f"array_{n}")
        yoke(sx)
        panel(sx, 0)
        part(r, J, f"tip_{n}")
        panel(sx, 1)


def arcs(r, J, P, one):
    for k in (1, 2, 3):
        part(r, J, f"piece_{k}")
        r.draw("wave")
        one(arc_line(P, k))
        r.draw()


def cells(P, sx, k, edge, gap):
    """2 x 2 light cells of one panel."""
    x0, y0, x1, y1 = panel_box(P, sx, k)
    w, h = (x1 - x0 - 2 * edge - gap) / 2, (y1 - y0 - 2 * edge - gap) / 2
    return [box(x0 + edge + i * (w + gap), y0 + edge + j * (h + gap), x0 + edge + i * (w + gap) + w,
                y0 + edge + j * (h + gap) + h) for i in (0, 1) for j in (0, 1)]


def draw_rounded(r, J, P):
    W, H = P["W"] / 2, P["H"] / 2

    def yoke(sx):
        r.capsule(tilt(sx * (W - 6), P["hy"]), tilt(sx * (W + P["g"] + 6), P["hy"]), P["yw"] / 2, fill="$metal")

    def panel(sx, k):
        x0, y0, x1, y1 = panel_box(P, sx, k)
        r.poly(turn(even(fillet(box(x0, y0, x1, y1), 9, 6), 3)), "$panel", smooth=True)
        for c in cells(P, sx, k, 6.5, 5.5):
            r.poly(turn(fillet(c, 4, 4)), "$cell", stroke="none")

    arrays(r, J, P, yoke, panel)
    part(r, J, "mast")
    x = -P["W"] * 0.2
    r.capsule(tilt(x, -H + 6), tilt(x, -H - P["mh"] + 4), 4, fill="$metal")
    r.circle(*tilt(x, -H - P["mh"]), P["mr"], "$metal")
    part(r, J, "dish")
    r.poly(turn(even(hull(P), 3)), "$dish.shade", smooth=True)
    r.poly(turn(rim(P)), "$dish", stroke="none", smooth=True)
    part(r, J, "feed")
    r.capsule(tilt(0, rim_y(P)), tilt(0, rim_y(P) + P["FL"]), 3.5, P["fr"], fill="$head")
    part(r, J, "body")
    r.poly(turn(even(fillet(box(-W, -H, W, H), 15, 6), 3)), "$foil", smooth=True)
    r.poly(turn(fillet([[W * 0.45, -H + P["cap"]], [W - 3, -H + P["cap"]], [W - 3, H - 3], [W * 0.1, H - 3]],
                       [0, 0, 12, 6], 6)), "$foil.shade", stroke="none")
    r.poly(turn(fillet(box(-W + 3, -H + 3, W - 3, -H + P["cap"] + 3), [12, 12, 0, 0], 6)), "$metal", stroke="none")
    arcs(r, J, P, lambda p: r.poly(even(thick(turn(p), P["arc_w"]), 3), "$signal", smooth=True))


def draw_simple(r, J, P):
    W, H = P["W"] / 2, P["H"] / 2

    def yoke(sx):
        x0, x1 = sorted((sx * (W - 6), sx * (W + P["g"] + 4)))
        r.poly(turn(box(x0, P["hy"] - P["yw"] / 2, x1, P["hy"] + P["yw"] / 2)), "$metal")

    def panel(sx, k):
        x0, y0, x1, y1 = panel_box(P, sx, k)
        a, b = [x0 + (x1 - x0) * 0.42, y1 + 1], [x1 + 1, y0 + (y1 - y0) * 0.3]
        full = fillet(box(x0, y0, x1, y1), 3, 2)
        r.poly(turn(full), "$panel")
        _, dark = shade_split(full, a, b, least=4)
        if dark:
            r.poly(turn(dark), "$panel.shade", stroke="none")
        for c in cells(P, sx, k, 5.5, 5):
            r.poly(turn(c), "$cell", stroke="none")
            _, dark = shade_split(c, a, b, least=5)
            if dark:
                r.poly(turn(dark), "$cell.shade", stroke="none")

    arrays(r, J, P, yoke, panel)
    part(r, J, "mast")
    x, m = -P["W"] * 0.2, P["mr"]
    r.poly(turn(box(x - 3, -H - P["mh"], x + 3, -H + 5)), "$metal")
    r.poly(turn(fillet(box(x - m, -H - P["mh"] - m, x + m, -H - P["mh"] + m), 1.5, 2)), "$metal")
    part(r, J, "dish")
    r.poly(turn(hull(P, 6)), "$dish.shade")
    r.poly(turn(rim(P, 12)), "$dish", stroke="none")
    part(r, J, "feed")
    y = rim_y(P)
    r.poly(turn([[-3, y], [3, y], [P["fr"], y + P["FL"] + P["fr"]], [-P["fr"], y + P["FL"] + P["fr"]]]), "$head")
    part(r, J, "body")
    full = fillet(box(-W, -H, W, H), 5, 2)
    r.poly(turn(full), "$foil")
    _, dark = shade_split(full, [-W * 0.25, H + 1], [W + 1, -H * 0.35], least=4)
    if dark:
        r.poly(turn(dark), "$foil.shade", stroke="none")
    r.poly(turn(fillet(box(-W + 1.5, -H + 1.5, W - 1.5, -H + P["cap"]), [4, 4, 0, 0], 2)), "$metal", stroke="none")
    arcs(r, J, P, lambda p: r.poly(thick(turn(p[::2]), P["arc_w"], join="mitre", cap="butt"), "$signal"))


def draw_professional(r, J, P):
    W, H = P["W"] / 2, P["H"] / 2

    def yoke(sx):
        a, b, h = sx * (W - 3), sx * (W + P["g"] + 1), P["PH"] * 0.3
        r.poly(turn([[a, P["hy"] - 2.5], [b, P["hy"] - h - 2], [b, P["hy"] - h + 2], [sx * (W + 4), P["hy"]],
                     [b, P["hy"] + h - 2], [b, P["hy"] + h + 2], [a, P["hy"] + 2.5]]), "$metal")

    def panel(sx, k):
        x0, y0, x1, y1 = panel_box(P, sx, k)
        r.poly(turn(fillet(box(x0, y0, x1, y1), 1.5, 2)), "$panel")
        r.poly(turn(box(x0 + 1.5, y1 - 8, x1 - 1.5, y1 - 1.5)), "$panel.shade", stroke="none")
        r.poly(turn([[x0 + 9, y0 + 1.5], [x0 + 17, y0 + 1.5], [x0 + 9, y1 - 8], [x0 + 2, y1 - 8]]), "$panel.light",
               stroke="none")
        for i in (1, 2):
            x = x0 + (x1 - x0) * i / 3
            r.poly(turn(box(x - 1.4, y0 + 1.5, x + 1.4, y1 - 1.5)), "$cell", stroke="none")
        y = (y0 + y1) / 2
        r.poly(turn(box(x0 + 1.5, y - 1.4, x1 - 1.5, y + 1.4)), "$cell", stroke="none")

    arrays(r, J, P, yoke, panel)
    part(r, J, "mast")
    x = -W * 0.45
    r.capsule(tilt(x, -H + 3), tilt(x, -H - P["mh"]), 1.8, 1.5, fill="$metal")
    r.circle(*tilt(x, -H - P["mh"]), P["mr"], "$metal")
    part(r, J, "dish")
    y = rim_y(P)
    r.poly(turn(box(-4, H - 3, 4, y - P["dp"] + 3)), "$metal")
    r.poly(turn(even(hull(P), 2)), "$dish")
    r.poly(turn(rim(P, 48, 0.99)), "$dish.shade")
    r.poly(turn([[P["a"] * 0.86 * math.cos(math.radians(d)), y + P["b"] * k * math.sin(math.radians(d))]
                 for k, ds in ((0.84, range(15, 166, 10)), (0.1, range(155, 16, -10))) for d in ds]), "$dish.light",
           stroke="none")
    part(r, J, "feed")
    for s in (-1, 1):
        r.capsule(tilt(s * P["a"] * 0.7, y + P["b"] * 0.4), tilt(s * 2, y + P["FL"]), 1.6, fill="$metal")
    r.poly(turn(fillet([[-2.5, y + P["FL"] - 5], [2.5, y + P["FL"] - 5], [P["fr"] + 1, y + P["FL"] + P["fr"]],
                        [-P["fr"] - 1, y + P["FL"] + P["fr"]]], 1, 2)), "$head")
    part(r, J, "body")
    r.poly(turn(fillet(box(-W, -H, W, H), 2.5, 3)), "$foil")
    r.poly(turn(box(W * 0.35, -H + P["cap"], W - 1, H - P["cap"] * 0.6)), "$foil.shade", stroke="none")
    r.poly(turn(thick([[-W + 6, -H + P["cap"] + 5], [-W + 6, H * 0.2]], 3.4)), "$foil.light", stroke="none")
    for y0, y1 in ((-H, -H + P["cap"]), (H - P["cap"] * 0.6, H)):
        r.poly(turn(fillet(box(-W, y0, W, y1), 1.5, 2)), "$metal")
    r.poly(turn(fillet(box(-W * 0.35, -4, W * 0.15, 9), 1.5, 2)), "$metal")
    arcs(r, J, P, lambda p: r.poly(thick(turn(p), P["arc_w"]), "$signal"))


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    """One style of the satellite: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    r = Rig("Satellite", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, joints(P), P)
    r.data["parts"].sort(key=lambda p: list(SKELETON).index(p["id"]))
    r.ground()
    bx0, by0, bx1, by1 = bounds(r.shapes())
    k = SPAN_CM / (2 * span(P, 1)[1])
    r.asset(style=style, **META, size_cm={"h": round((by1 - by0) * k), "w": round((bx1 - bx0) * k), "d": 220},
            ground=[0, 0])  # it floats: the signal arcs leave below it, the box stays where it was
    r.view("side", {})

    def pose(wave, folded):
        out = {f"piece_{i}": {"swap": "wave" if wave else "plain"} for i in (1, 2, 3)}
        for sx, n in ((-1, "l"), (1, "r")):
            dx, dy = tilt(-sx * P["L"], 0) if folded else (0, 0)
            out[f"array_{n}"] = {"rotate": -90 * sx if folded else 0}
            out[f"tip_{n}"] = {"x": in_px(dx), "y": in_px(dy)}
        return out

    r.state("on", pose(True, False))
    r.state("off", pose(False, False))
    r.state("stowed", pose(False, True))
    r.data["description"] = (f"{style.capitalize()} satellite: a gold foil body between two blue solar arrays, a white "
                             "dish with a feed horn facing down and right, a rod antenna on top. States: on (three "
                             "signal arcs leave the dish; the ripple clip bobs them in turn), off (quiet, arrays "
                             "open) and stowed (the outer panels slide in and the arrays fold up along the body; do "
                             "\"off\" unfolds them). It floats: no ground shadow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "satellite"),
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
        sheet.save(os.path.join(a.out, f"satellite-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
