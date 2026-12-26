#!/usr/bin/env python3
"""Wing in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the arm with its covert band and the secondary feathers hanging from it, joint at the
  shoulder so a sway rocks the whole wing about its root) and prop (the primary feather fan, joint at the wrist,
  behind the coverts: the built-in sway flutters it about the wrist, so sway reads as a slow flap); the same in
  every style;
- ``PROPS``: proportions per style (shoulder / elbow / wrist, feather lengths, widths, angles);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the blue / brown colour variants.

    python scripts/dev/assets/items/wing.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wing.py --style simple --save

One spread bird / angel wing seen flat from above: the shoulder low on the left, the leading edge arching up to the
wrist, the long primaries fanning up and to the right, the secondaries hanging down along the trailing edge, a
tinted covert band over the arm. Styles differ by shape language: rounded = fat pill feathers with round ends
under one soft covert blob, flat (no shade, no gloss); simple = cut-card feathers: straight-sided blades with
pointed tips, each cut down its shaft by one hard chord shade, a faceted covert block with a zigzag edge;
professional = real-ratio curved tapered feathers with thin shaft creases, the trailing half of each in a hard
shade, a scalloped covert band and a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, ribbon, shade_split, soft, spline  # noqa: E402

META = dict(id="wing", name="wing", emoji="1FABD", group="animals_nature", subgroup="animal-bird",
            tags=["wing", "bird wing", "angel wing", "feathers", "flight", "fly", "bird", "angel", "freedom"],
            kind="prop", template="object_rigid", drawn="side", main="feather", tier=2,
            aliases=["bird wing", "angel wing", "feathered wing"])
SPAN_CM = 60.0

# part id: (parent, z); the primary fan sits behind the arm's coverts so its turn about the wrist never shows
# a seam
SKELETON = {"body": (None, 0), "prop": ("body", -1)}

PROPS = {
    "rounded": {"S": (-80, -46), "E": (-40, -98), "W": (6, -122), "fw": 30,
                "prim": [(-36, 96, 0, 0), (-18, 100, 6, 4), (0, 94, 14, 8), (18, 82, 24, 12), (36, 70, 34, 14)],
                "sec": [(0.18, 88, 56), (0.38, 78, 60), (0.58, 68, 62), (0.78, 58, 62)], "band": 38},
    "simple": {"S": (-80, -46), "E": (-40, -98), "W": (6, -122), "fw": 26,
               "prim": [(-38, 100, 0, 0), (-21, 104, 5, 4), (-4, 98, 12, 7), (13, 88, 20, 10), (30, 76, 29, 12),
                        (46, 66, 38, 14)],
               "sec": [(0.14, 92, 52), (0.32, 82, 58), (0.5, 74, 60), (0.68, 66, 62)], "band": 32},
    "professional": {"S": (-80, -46), "E": (-40, -98), "W": (6, -122), "fw": 21,
                     "prim": [(-40, 104, 0, 0), (-28, 108, 3, 3), (-16, 106, 7, 5), (-4, 100, 12, 7),
                              (8, 92, 17, 9), (20, 84, 22, 11), (32, 76, 28, 13), (44, 68, 34, 15)],
                     "sec": [(0.1, 96, 46), (0.24, 88, 54), (0.38, 82, 58), (0.52, 76, 60), (0.66, 70, 62)],
                     "band": 30},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def unit(a):
    r = math.radians(a)
    return math.cos(r), math.sin(r)


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def arm_at(P, t):
    """A point on the arm (shoulder -> elbow -> wrist) at share t."""
    S, E, W = P["S"], P["E"], P["W"]
    return lerp(S, E, t / 0.5) if t <= 0.5 else lerp(E, W, (t - 0.5) / 0.5)


def primaries(P):
    """[(base, tip, angle)] leading -> trailing: bases step back from the wrist towards the elbow."""
    E, W = P["E"], P["W"]
    dx, dy = E[0] - W[0], E[1] - W[1]
    n = math.hypot(dx, dy)
    out = []
    for a, L, back, drop in P["prim"]:
        b = (W[0] + dx / n * back, W[1] + dy / n * back + drop)
        u = unit(a)
        out.append((b, (b[0] + u[0] * L, b[1] + u[1] * L), a))
    return out


def secondaries(P):
    out = []
    for t, a, L in P["sec"]:
        b = arm_at(P, t)
        u = unit(a)
        out.append((b, (b[0] + u[0] * L, b[1] + u[1] * L), a))
    return out


def joints(P):
    return {"body": P["S"], "prop": P["W"]}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def lead_edge(P):
    """The leading edge, shoulder -> a little past the wrist (the arm's top line)."""
    S, E, W = P["S"], P["E"], P["W"]
    return [(S[0] - 4, S[1] + 8), (S[0] + 2, S[1] - 22), (E[0] - 6, E[1] - 8), (E[0] + 24, E[1] - 22),
            (W[0] - 4, W[1] - 10), (W[0] + 14, W[1] - 10)]


def arm_hull(P):
    """The arm region: the leading edge, round the wrist, back along the band's lower edge to the shoulder."""
    S, E, W = P["S"], P["E"], P["W"]
    d = P["band"]
    low = [(W[0] + 20, W[1] + 6), (W[0] + 6, W[1] + d * 0.7), (E[0] + 18, E[1] + d * 0.8),
           (E[0] - 6, E[1] + d * 1.0), (S[0] + 14, S[1] + d * 0.7), (S[0] + 2, S[1] + d * 0.45)]
    return lead_edge(P) + low


def band_edge(P, k, dips=4, depth=7.0, reach=0):
    """Covert band marking: the leading edge (inset k) and a lower edge with ``dips`` scallops."""
    S, E, W = P["S"], P["E"], P["W"]
    d = P["band"] * 0.78
    top = [(x + k * 0.6, y + k) for x, y in lead_edge(P)[:len(lead_edge(P)) - 1 + reach]]
    a, b = (W[0] + 8, W[1] + d * 0.45), (S[0] + 8, S[1] + d * 0.5)
    mid = (E[0] - 2, E[1] + d * 0.95)
    low = []
    for i in range(dips * 2 + 1):
        t = i / (dips * 2)
        p = lerp(a, mid, t * 2) if t <= 0.5 else lerp(mid, b, (t - 0.5) * 2)
        low.append((p[0], p[1] + (depth if i % 2 else 0.0)))
    return top + low


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(even(soft(arm_hull(P), 14, 40), 3), "$feather", smooth=True)
    hw = P["fw"] / 2
    for b, t, a in secondaries(P):
        u = unit(a)
        r.capsule((b[0] + u[0] * hw, b[1] + u[1] * hw), t, hw, hw * 0.9, fill="$feather")
    r.poly(even(soft(band_edge(P, 8, 3, 16.0), 4, 48), 3), "$covert", stroke="none", smooth=True)
    part(r, J, "prop")
    for b, t, _ in primaries(P):
        r.capsule(b, t, hw * 0.95, hw * 0.85, fill="$feather")


def blade_simple(b, t, w, tip=0.82):
    ax, ay = t[0] - b[0], t[1] - b[1]
    n = math.hypot(ax, ay)
    ux, uy = ax / n, ay / n
    px, py = -uy, ux
    h = w / 2
    m = (b[0] + ax * tip, b[1] + ay * tip)
    pts = [(b[0] + px * h * 0.9, b[1] + py * h * 0.9), (m[0] + px * h, m[1] + py * h), t,
           (m[0] - px * h, m[1] - py * h), (b[0] - px * h * 0.9, b[1] - py * h * 0.9)]
    return fillet(pts, [1.5, 2.5, 2.0, 2.5, 1.5], n=3)


def shade_feather(r, pts, b, t):
    ax, ay = t[0] - b[0], t[1] - b[1]
    lit, dark = shade_split(pts, (b[0] - ax * 0.2, b[1] - ay * 0.2), (t[0] + ax * 0.2, t[1] + ay * 0.2), least=6)
    if dark:
        r.poly(dark, "$feather.shade", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body")
    hull = fillet(arm_hull(P), 4, n=3)
    r.poly(hull, "$feather")
    for b, t, _ in secondaries(P):
        pts = blade_simple(b, t, P["fw"])
        r.poly(pts, "$feather")
        shade_feather(r, pts, b, t)
    band = band_edge(P, 7, 4, 8.0)
    r.poly(fillet(band, 1.5, n=2), "$covert", stroke="none")
    S, W = P["S"], P["W"]
    lit, dark = shade_split(fillet(band, 1.5, n=2), (S[0] - 10, S[1] + 10), (W[0] + 30, W[1] + 6), least=6)
    if dark:
        r.poly(dark, "$covert.shade", stroke="none")
    part(r, J, "prop")
    for b, t, _ in primaries(P):
        pts = blade_simple(b, t, P["fw"] * 0.95)
        r.poly(pts, "$feather")
        shade_feather(r, pts, b, t)


def blade_pro(b, t, w0, w1, bend=4.0, n=14):
    """A curved tapered feather: centre line bowed by ``bend`` (towards the trailing side), round tip."""
    ax, ay = t[0] - b[0], t[1] - b[1]
    L = math.hypot(ax, ay)
    ux, uy = ax / L, ay / L
    px, py = -uy, ux
    cen = []
    for i in range(n + 1):
        s = i / n
        k = bend * math.sin(math.pi * s)
        cen.append((b[0] + ax * s + px * k, b[1] + ay * s + py * k))
    left, right = [], []
    for i, (x, y) in enumerate(cen[:-1]):
        s = i / n
        w = (w0 + (w1 - w0) * s) / 2
        left.append((x + px * w, y + py * w))
        right.append((x - px * w, y - py * w))
    tip = cen[-1]
    cap = [(tip[0] - ux * w1 / 2 + math.cos(a) * w1 / 2 * px + math.sin(a) * w1 / 2 * ux,
            tip[1] - uy * w1 / 2 + math.cos(a) * w1 / 2 * py + math.sin(a) * w1 / 2 * uy)
           for a in [math.pi * j / 6 for j in range(7)]]
    return left + cap + list(reversed(right)), cen, (px, py)


def feather_pro(r, b, t, w, shade=True):
    pts, cen, (px, py) = blade_pro(b, t, w, w * 0.82)
    r.poly(pts, "$feather")
    if shade:
        side = 1 if (px + py) > 0 else -1
        n = len(cen) - 1
        half = [(x + side * px * 1.0, y + side * py * 1.0) for x, y in cen[:-1]]
        edge = [(x + side * px * (w * (1 - 0.18 * i / n) / 2 - 2.0), y + side * py * (w * (1 - 0.18 * i / n) / 2 - 2.0))
                for i, (x, y) in enumerate(cen[:-1])]
        r.poly(half + list(reversed(edge)), "$feather.shade", stroke="none")
    r.poly(ribbon(cen[1:-1], 1.6, 0.8), "$feather.shade", stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    r.poly(soft(arm_hull(P), 10, 48), "$feather", smooth=True)
    for b, t, _ in secondaries(P):
        feather_pro(r, b, t, P["fw"])
    r.poly(soft(band_edge(P, 4, 5, 6.0, reach=1), 3, 64), "$covert", stroke="none")
    E, W = P["E"], P["W"]
    g = lerp(E, W, 0.35)
    r.ellipse(g[0] + 2, g[1] + 7, 18, 2.2, "#ffffff", rotate=-28, stroke="none")
    part(r, J, "prop")
    for b, t, _ in primaries(P):
        feather_pro(r, b, t, P["fw"])


COLOURS = {
    "rounded": {"feather": "#ffffff", "covert": "#bfe3ff", "line": "#2c3a50"},
    "simple": {"feather": "#ffffff", "covert": "#c6e2fb", "line": "#45546a"},
    "professional": {"feather": "#f3f5f8", "covert": "#dbe3ec", "line": "#4a5566"},
}
VARIANTS = {
    "blue": {
        "rounded": {"feather": "#3d8bff", "covert": "#bfe3ff", "line": "#143468"},
        "simple": {"feather": "#3d8bff", "covert": "#a9d0ff", "line": "#26569e"},
        "professional": {"feather": "#3a7cc4", "covert": "#9cc0e6", "line": "#17324e"},
    },
    "brown": {
        "rounded": {"feather": "#c98a4b", "covert": "#fff3dc", "line": "#4a2a10"},
        "simple": {"feather": "#c98a4b", "covert": "#f0d6b0", "line": "#6a4018"},
        "professional": {"feather": "#975f3c", "covert": "#cf9f6e", "line": "#3c2618"},
    },
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "fat pill feathers with round ends under one soft pale-blue covert blob, flat",
        "simple": "straight-sided pointed feathers each cut by one hard chord shade, a faceted covert block",
        "professional": "curved tapered feathers with shaft creases and a hard trailing-half shade, a scalloped "
                        "covert band with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Wing", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    tip = primaries(P)[0][1]
    k = SPAN_CM / math.hypot(tip[0] - P["S"][0], tip[1] - P["S"][1])
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 6.0}, **META)
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.data["merge_outline"] = ["prop"]
    r.data["description"] = (f"{style.capitalize()} spread bird / angel wing seen flat, shoulder low on the left, "
                             f"primaries fanning up and right: {LOOK[style]}; white by default, colour variants "
                             "blue, brown; the root (body) pivots at the shoulder and the primary fan (prop) at the "
                             "wrist, so sway rocks it like a slow flap.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "wing"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wing-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
