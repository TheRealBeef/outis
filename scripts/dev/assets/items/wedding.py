#!/usr/bin/env python3
"""Wedding (a wedding chapel) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, on y 0: a gabled nave behind a square bell tower with a spire), heart (the big heart on
  the spire), door_l / door_r (double doors, folding about their outer jambs), bell (hangs in the tower's arch),
  prop (little hearts that rise while the bells ring), the same in every style;
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states closed / open / ringing + the lights-on variant.

    python scripts/dev/assets/items/wedding.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wedding.py --style simple --save

Styles differ by shape language: rounded = plump soft hulls, a fat spire and a fat heart; simple = cut-card blocks,
faceted heart and arches, one straight-chord shade per block; professional = real-ratio chapel with framed lancet
windows, panelled doors, steps, a shaded spire face and a gloss streak on the heart.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="wedding", name="wedding", emoji="1F492", group="travel_places", subgroup="place-building",
            tags=["wedding", "chapel", "marriage", "church", "love", "heart", "bell", "building", "place"],
            kind="place", template="object_rigid", size_cm={"h": 1250, "w": 1080}, drawn="side", main="walls", tier=2,
            aliases=["wedding chapel", "marriage chapel"])

# part id: (parent, z)
SKELETON = {"body": (None, 0), "heart": ("body", 1), "door_l": ("body", 2), "door_r": ("body", 2),
            "bell": ("body", 3), "prop": ("body", 4)}

# N / Hn / R = nave half width, wall height, ridge height; ev = eave overhang; T / Ht = tower half width, height;
# te = spire overhang; S = spire tip height; hw / hh = heart width, height; D / dh = door half width, height;
# B / b0 / b1 = bell arch half width, sill, top; win = window centre x, half width, sill, top
PROPS = {
    "rounded": {"N": 74, "Hn": 58, "R": 116, "ev": 12, "T": 34, "Ht": 106, "te": 9, "S": 152, "hw": 40, "hh": 36,
                "D": 19, "dh": 48, "B": 15, "b0": 60, "b1": 93, "win": (54, 9, 16, 46)},
    "simple": {"N": 76, "Hn": 58, "R": 114, "ev": 11, "T": 32, "Ht": 106, "te": 8, "S": 156, "hw": 34, "hh": 31,
               "D": 18, "dh": 46, "B": 14, "b0": 62, "b1": 95, "win": (55, 9, 16, 46)},
    "professional": {"N": 78, "Hn": 60, "R": 112, "ev": 8, "T": 27, "Ht": 110, "te": 5, "S": 168, "hw": 25, "hh": 23,
                     "D": 14, "dh": 46, "B": 11, "b0": 72, "b1": 102, "win": (53, 7.5, 18, 48)},
}


def joints(P):
    return {"body": (0, 0), "heart": (0, -P["S"] - P["hh"] * 0.35), "door_l": (-P["D"], -P["dh"] / 2),
            "door_r": (P["D"], -P["dh"] / 2), "bell": (0, -P["b1"] + 4), "prop": (0, -P["Ht"] - 14)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = pid if pid in ("body", "prop") else None
    emit = {"preset": "steam", "copies": 3, "distance": 1.2} if pid == "prop" else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=emit)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def arch(x0, x1, y0, y1, kind="round", n=14):
    """A doorway outline from sill y0 up to top y1: a round, cut (faceted) or pointed (lancet) head."""
    c, h = (x0 + x1) / 2, (x1 - x0) / 2
    if kind == "cut":
        k = h * 0.55
        return [(x0, y0), (x0, y1 + k), (c - h * 0.45, y1), (c + h * 0.45, y1), (x1, y1 + k), (x1, y0)]
    if kind == "lancet":
        spring, rise = y1 + h * 1.45, h * 1.45
        left = [(x0 + h * (1 - math.cos(math.pi / 2 * i / n)) ** 0.9, spring - rise * math.sin(math.pi / 2 * i / n))
                for i in range(n + 1)]
        return [(x0, y0)] + left + [(2 * c - x, y) for x, y in reversed(left[:-1])] + [(x1, y0)]
    top = [(c - h * math.cos(math.pi * i / n), y1 + h - h * math.sin(math.pi * i / n)) for i in range(n + 1)]
    return [(x0, y0)] + top + [(x1, y0)]


def half(pts, side):
    """The left (-1) or right (1) half of a symmetric outline about x 0."""
    if side < 0:
        kept = [p for p in pts if p[0] < -0.01]
        top = min(p[1] for p in pts)
        return kept + [(0, top), (0, pts[0][1])]
    return [(-x, y) for x, y in half(pts, -1)]


def heart(cx, tip, w, h, facets=0):
    """A heart with its tip at (cx, tip): a smooth contour, or a few straight cuts (facets)."""
    if facets:
        right = [(0, -0.76), (0.13, -0.93), (0.31, -1.0), (0.46, -0.9), (0.5, -0.68), (0.42, -0.45), (0, 0)]
        pts = right + [(-x, y) for x, y in reversed(right[1:-1])]
        return [(cx + x * w, tip + y * h) for x, y in pts]
    pts = []
    for i in range(48):
        t = 2 * math.pi * i / 48
        x = math.sin(t) ** 3 / 2
        y = (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t) + 17) / 28.9
        pts.append((cx + x * w, tip - y * h))
    return pts


def soft_poly(r, pts, fill, rad=8, **kw):
    r.poly(even(fillet(pts, rad), 3), fill, smooth=True, **kw)


def nave(P):
    N, Hn, R = P["N"], P["Hn"], P["R"]
    return [(-N, 0), (-N, -Hn), (0, -R + 6), (N, -Hn), (N, 0)]


def roof(P, t):
    """The nave's roof: two slopes t thick (measured straight down) with the eaves past the walls."""
    N, Hn, R, ev = P["N"], P["Hn"], P["R"], P["ev"]
    k = (R - Hn) / N
    y = -Hn + ev * k
    return [(-N - ev, y), (0, -R), (N + ev, y), (N + ev, y + t * 0.75), (0, -R + t), (-N - ev, y + t * 0.75)]


def bell_shape(x, y, s):
    """A bell hanging from (x, y), s = its height."""
    side = [(0.14, 0), (0.34, 0.14), (0.4, 0.5), (0.62, 0.86), (0.62, 1.0)]
    return [(x + a * s, y + b * s) for a, b in side] + [(x - a * s, y + b * s) for a, b in reversed(side)]


def draw_rounded(r, J, P):
    T, Ht, te, S, D = P["T"], P["Ht"], P["te"], P["S"], P["D"]
    part(r, J, "body")
    soft_poly(r, nave(P), "$nave", 10)
    soft_poly(r, roof(P, 22), "$roof", 7)
    r.rrect(-T, -Ht, 2 * T, Ht, 9, "$walls")
    soft_poly(r, [(-T - te, -Ht + 9), (0, -S - 8), (T + te, -Ht + 9)], "$roof", 9)
    wx, w, y0, y1 = P["win"]
    for c in (-wx, wx):
        r.poly(arch(c - w, c + w, -y0, -y1), "$glass", stroke="none")
    r.poly(arch(-P["B"], P["B"], -P["b0"], -P["b1"]), "$dark", stroke="none")
    r.poly(arch(-D, D, 0, -P["dh"]), "$inside", stroke="none")
    part(r, J, "heart")
    r.poly(heart(0, -S + 6, P["hw"], P["hh"]), "$heart", smooth=True)
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.poly(half(arch(-D, D, 0, -P["dh"]), side), "$door.shade" if side > 0 else "$door", stroke="none")
        r.circle(side * 6.5, -21, 3, "$bell", stroke="none")
    part(r, J, "bell")
    x, y = J["bell"]
    r.circle(x, y + 18, 3.6, "$door", stroke="none")
    r.poly(even(fillet(bell_shape(x, y, 17.5), 2.5), 1.5), "$bell", stroke="none", smooth=True)
    part(r, J, "prop")
    r.draw("hearts")
    for hx, hy, s in ((-44, 0, 17), (46, -14, 15)):
        r.poly(heart(hx, J["prop"][1] + hy, s, s * 0.92), "$heart", stroke="none", smooth=True)
    r.draw()


def chorded(r, pts, fill, a, b, **kw):
    r.poly(pts, fill, **kw)
    _, dark = shade_split(pts, a, b, least=5)
    if dark:
        r.poly(dark, fill + ".shade", stroke="none")


def draw_simple(r, J, P):
    N, Hn, T, Ht, te, S, D = P["N"], P["Hn"], P["T"], P["Ht"], P["te"], P["S"], P["D"]
    part(r, J, "body")
    r.poly(nave(P), "$nave")
    r.poly([(N, 0), (N, -Hn * 0.72), (T + 6, 0)], "$nave.shade", stroke="none")
    rf = roof(P, 20)
    r.poly(rf, "$roof")
    r.poly([rf[1], rf[2], rf[3], rf[4]], "$roof.shade", stroke="none")
    chorded(r, rect(-T, -Ht, T, 0), "$walls", (T, -Ht * 0.62), (T * 0.1, 0))
    chorded(r, [(-T - te, -Ht), (0, -S - 4), (T + te, -Ht), (T + te - 4, -Ht + 8), (-T - te + 4, -Ht + 8)], "$roof",
            (T * 0.12, -S), (T * 0.42, -Ht + 8))
    wx, w, y0, y1 = P["win"]
    for c in (-wx, wx):
        r.poly(arch(c - w, c + w, -y0, -y1, "cut"), "$glass", stroke="none")
    r.poly(arch(-P["B"], P["B"], -P["b0"], -P["b1"], "cut"), "$dark", stroke="none")
    r.poly(arch(-D, D, 0, -P["dh"], "cut"), "$inside", stroke="none")
    part(r, J, "heart")
    chorded(r, heart(0, -S + 4, P["hw"], P["hh"], 1), "$heart", (P["hw"] * 0.42, -S - P["hh"] * 0.62),
            (-P["hw"] * 0.12, -S + 4))
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.poly(half(arch(-D, D, 0, -P["dh"], "cut"), side), "$door.shade" if side > 0 else "$door", stroke="none")
        r.rect(side * 6.5 - 2.5, -24, 5, 5.5, "$bell", stroke="none")
    part(r, J, "bell")
    x, y = J["bell"]
    r.rect(x - 2.6, y + 15, 5.2, 5.5, "$door", stroke="none")
    r.poly(bell_shape(x, y, 17), "$bell", stroke="none")
    part(r, J, "prop")
    r.draw("hearts")
    for hx, hy, s in ((-43, 0, 16), (45, -14, 14)):
        r.poly(heart(hx, J["prop"][1] + hy, s, s * 0.92, 1), "$heart", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    N, Hn, T, Ht, te, S, D = P["N"], P["Hn"], P["T"], P["Ht"], P["te"], P["S"], P["D"]
    part(r, J, "body")
    r.poly(nave(P), "$nave")
    r.poly([(T, 0), (T, -Hn - 28), (T + 7, -Hn - 23), (T + 7, 0)], "$nave.shade", stroke="none")
    r.poly(rect(N - 5, -Hn, N, 0), "$nave.shade", stroke="none")
    rf = roof(P, 12)
    r.poly(rf, "$roof")
    r.poly([rf[1], rf[2], rf[3], rf[4]], "$roof.shade", stroke="none")
    r.poly(rect(-T, -Ht, T, 0), "$walls")
    r.poly(rect(T - 6, -Ht, T, 0), "$walls.shade", stroke="none")
    r.poly(rect(-T - 1.5, -66, T + 1.5, -62), "$walls")
    spire = [(-T - te, -Ht), (-T * 0.62, -Ht - 13), (0, -S), (T * 0.62, -Ht - 13), (T + te, -Ht)]
    r.poly(spire, "$roof")
    r.poly([(T * 0.24, -Ht), (T * 0.2, -Ht - 13), (0, -S), (T * 0.62, -Ht - 13), (T + te, -Ht)], "$roof.shade",
           stroke="none")
    r.poly([(-T * 0.44, -Ht - 14), (-3.4, -S + 14), (-3, -S + 20), (-T * 0.3, -Ht - 14)], "$roof.light", stroke="none")
    r.poly(rect(-T - te, -Ht - 1, T + te, -Ht + 3), "$walls")
    wx, w, y0, y1 = P["win"]
    for c in (-wx, wx):
        r.poly(arch(c - w - 2.5, c + w + 2.5, -y0 + 2, -y1 - 4, "lancet"), "$walls")
        r.poly(arch(c - w, c + w, -y0, -y1, "lancet"), "$glass")
        r.poly(rect(c - 1.25, -y1 + 3, c + 1.25, -y0), "$walls", stroke="none")
        r.poly(rect(c - w, -y0 - 14, c + w, -y0 - 11.5), "$walls", stroke="none")
        r.poly([(c - w + 1.8, -y0 - 17), (c - 2.4, -y0 - 24), (c - 2.4, -y0 - 20.5), (c - w + 1.8, -y0 - 15.5)],
               "#ffffff", stroke="none")
    r.poly(arch(-P["B"], P["B"], -P["b0"], -P["b1"], "round"), "$dark")
    r.poly(arch(-D - 3.5, D + 3.5, 0, -P["dh"] - 5, "lancet"), "$nave")
    r.poly(arch(-D, D, -6, -P["dh"], "lancet"), "$inside", stroke="none")
    r.poly(rect(-D - 7, -6, D + 7, -3), "$walls")
    r.poly(rect(-D - 11, -3, D + 11, 0), "$walls")
    part(r, J, "heart")
    hw, hh, tip = P["hw"], P["hh"], -S + 4
    r.poly(heart(0, tip, hw, hh), "$heart", smooth=True)
    r.poly([(hw * 0.44, tip - hh * 0.78), (hw * 0.47, tip - hh * 0.62), (hw * 0.36, tip - hh * 0.4), (0.6, tip - 2),
            (0.2, tip - hh * 0.2), (hw * 0.26, tip - hh * 0.45)], "$heart.shade", stroke="none")
    r.poly([(-hw * 0.38, tip - hh * 0.6), (-hw * 0.36, tip - hh * 0.78), (-hw * 0.22, tip - hh * 0.88),
            (-hw * 0.2, tip - hh * 0.8), (-hw * 0.28, tip - hh * 0.72)], "#ffffff", stroke="none")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        r.poly(half(arch(-D, D, -6, -P["dh"], "lancet"), side), "$door")
        a, b = sorted((side * 3, side * (D - 2.6)))
        r.poly(rect(a, -18, b, -8.5), "$door.shade", stroke="none")
        r.poly(rect(a, -32, b, -21), "$door.shade", stroke="none")
        r.circle(side * 2.6, -19.6, 1.4, "$bell", stroke="none")
    part(r, J, "bell")
    x, y = J["bell"]
    r.circle(x, y + 14.5, 2.4, "$door", stroke="none")
    r.poly(even(fillet(bell_shape(x, y, 14), 1.2), 1.2), "$bell", smooth=True)
    r.poly([(x - 4.2, y + 10), (x - 3.8, y + 3.4), (x - 1.4, y + 2.6), (x - 1.6, y + 10)], "$bell.light", stroke="none")
    part(r, J, "prop")
    r.draw("hearts")
    for hx, hy, s in ((-38, 0, 13), (40, -14, 11)):
        r.poly(heart(hx, J["prop"][1] + hy, s, s * 0.92), "$heart", stroke="none", smooth=True)
    r.draw()


COLOURS = {
    "rounded": {"walls": "#ffffff", "nave": "#ffd3dc", "roof": "#ff8fa3", "heart": "#e8443a", "glass": "#bfe3ff",
                "door": "#c98a4b", "inside": "#ffe9a8", "dark": "#7a4a5a", "bell": "#ffd23f", "line": "#5a1a30"},
    "simple": {"walls": "#ffffff", "nave": "#ffd3dc", "roof": "#ff8fa3", "heart": "#e8443a", "glass": "#a5d3ff",
               "door": "#c98a4b", "inside": "#ffe9a8", "dark": "#7a4a5a", "bell": "#ffd23f", "line": "#93405a"},
    "professional": {"walls": "#f6f3f0", "nave": "#ecd3d3", "roof": "#c97a8a", "heart": "#c94a3f",
                     "glass": "#a9cbe8", "door": "#975f3c", "inside": "#f0dca6", "dark": "#5e4450",
                     "bell": "#e2b843", "line": "#5c2e3b"},
}
LIGHTS = {"rounded": {"glass": "#ffd23f"}, "simple": {"glass": "#ffd23f"}, "professional": {"glass": "#e2b843"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump soft hulls, a fat spire and round-topped doors",
        "simple": "cut-card blocks, a faceted heart and arches, one straight shade per block",
        "professional": "a real-ratio chapel with lancet windows, panelled doors, steps and a shaded spire"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Wedding", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    shut = {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}}
    wide = {"door_l": {"scale_x": 0.2}, "door_r": {"scale_x": 0.2}}
    still, swung = {"bell": {"rotate": 0}}, {"bell": {"rotate": 14}}
    none, hearts = {"prop": {"swap": "plain"}}, {"prop": {"swap": "hearts"}}
    r.state("closed", {**shut, **still, **none})
    r.state("open", {**wide, **still, **none})
    r.state("ringing", {**wide, **swung, **hearts})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} wedding chapel, front: {LOOK[style]}; a white bell tower with a "
                             "pink spire and a big red heart on top, a pale pink nave behind, a golden bell in the "
                             "tower arch, brown double doors. States closed (rest), open (doors open) and ringing "
                             "(doors open, the bell swung, little hearts rising); variant lights on (warm windows). "
                             "Large scenery: people stand in front of the doors.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "wedding"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wedding-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
