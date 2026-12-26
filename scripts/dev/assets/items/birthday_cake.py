#!/usr/bin/env python3
"""Birthday cake in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, on y 0: cake board, two iced tiers, berry dots, three striped candles) + prop (std
  prop: the three flames, joint on the candle tops: lit drawing / empty "out") + glow (lit state only), the same
  in every style;
- ``PROPS``: proportions per style (tier sizes, candle and flame sizes, corner radius, icing cap / drips);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states lit / out.

    python scripts/dev/assets/items/birthday_cake.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/birthday_cake.py --style simple --save

Styles differ by shape language: rounded = soft hulls with big corners, round scallop drips, round berry dots,
plump teardrop flames, a soft shade band down the right; simple = straight-sided tiers with small corners,
straight-cut trapezoid drips, faceted berries and flames, one straight-chord shade per tier; professional = real
cake ratio, thin candles, round drips, hard shade strip on the right + white gloss streak on the left.

Rig coords: y down, ground at y 0 (the board), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="birthday_cake", name="birthday cake", emoji="1F382", group="food_drink", subgroup="food-sweet",
            tags=["birthday cake", "cake", "birthday", "candles", "party", "celebration", "dessert"], kind="food",
            template="object_rigid", size_cm={"h": 24, "w": 26}, drawn="side", main="icing", tier=1,
            aliases=["cake", "birthday"])

SKELETON = {"body": (None, 0, "body"), "board": ("body", -1, None), "candles": ("body", -2, None),
            "prop": ("body", 2, "prop")}

PROPS = {
    "rounded": {"bw": 70, "bh": 50, "tw": 50, "th": 40, "board_w": 84, "board_h": 11, "cw": 6.5, "ch": 30,
                "dx": 32, "fw": 7.5, "fh": 24, "rr": 18, "cap": 13, "drip": 10, "dot": 5.5},
    "simple": {"bw": 70, "bh": 48, "tw": 48, "th": 38, "board_w": 84, "board_h": 9, "cw": 5.5, "ch": 32,
               "dx": 30, "fw": 7, "fh": 24, "rr": 5, "cap": 11, "drip": 10, "dot": 5},
    "professional": {"bw": 72, "bh": 46, "tw": 50, "th": 36, "board_w": 86, "board_h": 6, "cw": 3.6, "ch": 36,
                     "dx": 26, "fw": 5.5, "fh": 20, "rr": 3, "cap": 9, "drip": 9, "dot": 3.6},
}


def joints(P):
    b0 = -P["board_h"] + 2
    b1 = b0 - P["bh"]
    t1 = b1 - P["th"]
    c1 = t1 - P["ch"]
    return {"body": (0, 0), "board": (0, 0), "candles": (0, t1), "b0": b0, "b1": b1, "t1": t1, "prop": (0, c1),
            "glow": (0, c1 - P["fh"] * 0.45)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def fillet_poly(corners, n=5):
    """A closed polygon through ``corners`` [(x, y, radius)], each corner rounded by a quadratic fillet of its
    radius (0 = sharp)."""
    out = []
    m = len(corners)
    for i, (x, y, rad) in enumerate(corners):
        if rad <= 0:
            out.append((x, y))
            continue
        ax, ay = corners[i - 1][:2]
        bx, by = corners[(i + 1) % m][:2]
        la, lb = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        p0 = (x + (ax - x) / la * rad, y + (ay - y) / la * rad)
        p2 = (x + (bx - x) / lb * rad, y + (by - y) / lb * rad)
        for j in range(n + 1):
            t = j / n
            out.append((round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * x + t * t * p2[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * y + t * t * p2[1], 2)))
    return out


def hull(J, P, rr, bottom):
    """Both tiers as one stepped outline (outer corners rounded by ``rr``, the shoulders' inner corners sharp)."""
    bw, tw, b1, t1 = P["bw"], P["tw"], J["b1"], J["t1"]
    return fillet_poly([(-bw, bottom, rr), (-bw, b1, rr), (-tw, b1, 0), (-tw, t1, rr), (tw, t1, rr), (tw, b1, 0),
                        (bw, b1, rr), (bw, bottom, rr)])


def fillet_path(corners):
    """The same rounded outline as fillet_poly as an SVG path (straight edges, quadratic corners)."""
    m, segs = len(corners), []
    for i, (x, y, rad) in enumerate(corners):
        ax, ay = corners[i - 1][:2]
        bx, by = corners[(i + 1) % m][:2]
        la, lb = math.hypot(ax - x, ay - y), math.hypot(bx - x, by - y)
        p0 = (round(x + (ax - x) / la * rad, 2), round(y + (ay - y) / la * rad, 2))
        p2 = (round(x + (bx - x) / lb * rad, 2), round(y + (by - y) / lb * rad, 2))
        segs.append(f"{'M' if i == 0 else 'L'} {p0[0]} {p0[1]} Q {x} {y} {p2[0]} {p2[1]}")
    return " ".join(segs) + " Z"


def box(x0, x1, top, bottom, rr):
    return fillet_poly([(x0, bottom, rr), (x0, top, rr), (x1, top, rr), (x1, bottom, rr)])


def right_strip(pts, xs):
    """The part of a polygon right of the vertical line x = xs (a hard shade strip)."""
    ys = [p[1] for p in pts]
    return chord_split(pts, (xs, max(ys) + 1), (xs, min(ys) - 1), least=3)[1]


def candle_part(r, J, P, rad, stripes, pitch, slant):
    part(r, J, "candles")
    for cx in candles_x(P):
        cw = P["cw"]
        r.rrect(cx - cw, J["prop"][1], cw * 2, P["ch"] + 8, rad, "$candle")
        for k in range(stripes):
            y = J["prop"][1] + 6 + k * pitch
            r.poly([(cx - cw + 1, y + slant), (cx + cw - 1, y), (cx + cw - 1, y + slant * 0.9),
                    (cx - cw + 1, y + slant * 1.9)], "$stripe", stroke="none")


def candles_x(P):
    return [-P["dx"], 0, P["dx"]]


def rr_top(x0, x1, top, rr, n=6):
    """The top edge of a rounded rect from the left side up over both corners (points)."""
    pts = []
    for j in range(n + 1):
        a = math.pi + (math.pi / 2) * j / n
        pts.append((x0 + rr + rr * math.cos(a), top + rr + rr * math.sin(a)))
    for j in range(n + 1):
        a = 1.5 * math.pi + (math.pi / 2) * j / n
        pts.append((x1 - rr + rr * math.cos(a), top + rr + rr * math.sin(a)))
    return pts


def drip_edge(x0, x1, base, drip, n, kind):
    """The icing's lower edge from x0 to x1 (pass right, left for a clockwise outline): ``n`` drips hanging below
    ``base``. kind round = smooth scallops (sine bumps), cut = straight-sided trapezoid tabs."""
    pts = []
    w = (x1 - x0) / n
    if kind == "round":
        steps = n * 10
        for j in range(steps + 1):
            t = n * j / steps
            k = min(int(t), n - 1)
            u = t - k
            depth = drip * (1.0 if k % 2 == 0 else 0.6)
            y = base + depth * max(0.0, math.sin(math.pi * u)) ** 1.4
            pts.append((round(x0 + w * t, 2), round(y, 2)))
        return pts
    for k in range(n):
        xa = x0 + k * w
        depth = drip * (1.0 if k % 2 == 0 else 0.6)
        pts += [(xa, base), (xa + w * 0.22, base), (xa + w * 0.3, base + depth), (xa + w * 0.7, base + depth),
                (xa + w * 0.78, base), (xa + w, base)]
    return pts


def icing(x0, x1, top, rr, cap, drip, n, kind, inset=0.0):
    """Icing cap of one tier: the tier's top (rounded corners) down to the drip edge."""
    top_pts = rr_top(x0 + inset, x1 - inset, top + inset, max(rr - inset, 0.5)) if rr > 2 else \
        [(x0 + inset, top + inset), (x1 - inset, top + inset)]
    return top_pts + drip_edge(x1 - inset, x0 + inset, top + cap, drip, n, kind)


def flame_path(cx, by, fw, fh):
    tip = by - fh
    return (f"M {cx} {tip} C {cx + fw * 0.5} {tip + fh * 0.3} {cx + fw * 1.25} {by - fh * 0.42} {cx + fw} "
            f"{by - fh * 0.2} C {cx + fw * 0.8} {by + 1} {cx - fw * 0.8} {by + 1} {cx - fw} {by - fh * 0.2} "
            f"C {cx - fw * 1.25} {by - fh * 0.42} {cx - fw * 0.5} {tip + fh * 0.3} {cx} {tip} Z")


def draw_rounded(r, J, P):
    b0, b1, t1 = J["b0"], J["b1"], J["t1"]
    bw, tw, rr = P["bw"], P["tw"], P["rr"]
    part(r, J, "body")
    r.path(fillet_path([(-bw, b0 + 4, rr), (-bw, b1, rr), (-tw, b1, 5), (-tw, t1, rr), (tw, t1, rr), (tw, b1, 5),
                        (bw, b1, rr), (bw, b0 + 4, rr)]), "$icing")
    r.path(f"M {bw * 0.58} {b1 + P['cap']} C {bw * 0.8} {b1 + P['cap'] + 4} {bw - 5} {b1 + 22} {bw - 5} {b0 - 10} "
           f"C {bw - 6} {b0 - 4} {bw * 0.8} {b0 - 2} {bw * 0.62} {b0 - 3} C {bw * 0.72} {b0 - 16} "
           f"{bw * 0.7} {b1 + 28} {bw * 0.58} {b1 + P['cap']} Z", "$icing.shade", stroke="none")
    r.poly(icing(-bw, bw, b1, rr, P["cap"], P["drip"], 6, "round", inset=0.5), "$frosting", stroke="none")
    for k in range(5):
        x = -bw * 0.62 + k * bw * 0.31
        r.ellipse(x, b0 - 13, P["dot"], P["dot"], "$berry", stroke="none")
    r.path(f"M {tw * 0.55} {t1 + P['cap']} C {tw * 0.8} {t1 + P['cap'] + 4} {tw - 5} {t1 + 20} {tw - 5} {b1 - 4} "
           f"L {tw * 0.6} {b1 - 1} C {tw * 0.68} {b1 - 12} {tw * 0.68} {t1 + 26} {tw * 0.55} {t1 + P['cap']} Z",
           "$icing.shade", stroke="none")
    r.poly(icing(-tw, tw, t1, rr, P["cap"], P["drip"], 4, "round", inset=0.5), "$frosting", stroke="none")
    part(r, J, "board")
    bwd, bh = P["board_w"], P["board_h"]
    r.rrect(-bwd, -bh, bwd * 2, bh, bh / 2, "$board")
    candle_part(r, J, P, P["cw"], 2, 11, 5)
    part(r, J, "prop")
    by = J["prop"][1] + 1
    for cx in candles_x(P):
        r.path(flame_path(cx, by, P["fw"], P["fh"]), "$flame")
        r.path(flame_path(cx, by - 1, P["fw"] * 0.5, P["fh"] * 0.55), "$flame_core", stroke="none")
    r.draw("out")
    r.draw()


def facet_dot(cx, cy, rad, n=6):
    return [(round(cx + rad * math.cos(2 * math.pi * j / n + math.pi / 6), 2),
             round(cy + rad * math.sin(2 * math.pi * j / n + math.pi / 6), 2)) for j in range(n)]


def facet_flame(cx, by, fw, fh):
    return [(cx, by - fh), (cx + fw * 0.95, by - fh * 0.42), (cx + fw * 0.7, by), (cx - fw * 0.7, by),
            (cx - fw * 0.95, by - fh * 0.42)]


def tier_simple(r, x0, x1, top, bottom, P, n):
    face = box(x0 + 0.5, x1 - 0.5, top + 0.5, bottom, P["rr"])
    lit, dark = chord_split(face, (x1 - (x1 - x0) * 0.42, bottom + 1), (x1 + 1, top + (bottom - top) * 0.3), least=6)
    if dark:
        r.poly(dark, "$icing.shade", stroke="none")
    ice = fillet_poly([(x0 + 1, top + P["cap"], 0), (x0 + 1, top + 1, P["rr"] - 1), (x1 - 1, top + 1, P["rr"] - 1),
                       (x1 - 1, top + P["cap"], 0)])[:-1] + drip_edge(x1 - 1, x0 + 1, top + P["cap"], P["drip"], n, "cut")
    r.poly(ice, "$frosting", stroke="none")


def draw_simple(r, J, P):
    b0, b1, t1 = J["b0"], J["b1"], J["t1"]
    bw, tw = P["bw"], P["tw"]
    part(r, J, "body")
    r.poly(hull(J, P, P["rr"], b0 + 3), "$icing")
    tier_simple(r, -bw, bw, b1, b0 + 3, P, 6)
    for k in range(5):
        x = -bw * 0.62 + k * bw * 0.31
        r.poly(facet_dot(x, b0 - 13, P["dot"] * 1.1), "$berry", stroke="none")
    tier_simple(r, -tw, tw, t1, b1, P, 4)
    part(r, J, "board")
    bwd, bh = P["board_w"], P["board_h"]
    r.poly([(-bwd, -bh), (bwd, -bh), (bwd - 5, 0), (-bwd + 5, 0)], "$board")
    candle_part(r, J, P, 1.5, 2, 12, 4)
    part(r, J, "prop")
    by = J["prop"][1] + 1
    for cx in candles_x(P):
        r.poly(facet_flame(cx, by, P["fw"], P["fh"]), "$flame")
        r.poly(facet_flame(cx, by - 1, P["fw"] * 0.5, P["fh"] * 0.55), "$flame_core", stroke="none")
    r.draw("out")
    r.draw()


def tier_pro(r, x0, x1, top, bottom, P, n):
    w = x1 - x0
    xs = x1 - w * 0.17
    strip = right_strip(box(x0 + 0.5, x1 - 0.5, top + 0.5, bottom - 0.5, P["rr"]), xs)
    if strip:
        r.poly(strip, "$icing.shade", stroke="none")
    ice = icing(x0, x1, top, P["rr"], P["cap"], P["drip"], n, "round")
    r.poly(ice, "$frosting")
    fs = right_strip(icing(x0, x1, top, P["rr"], P["cap"], P["drip"], n, "round", inset=0.6), xs)
    if fs:
        r.poly(fs, "$frosting.shade", stroke="none")
    gy = top + P["cap"] + P["drip"] + 3
    r.ellipse(x0 + w * 0.1, gy + 7, 2.2, 7, "#ffffff", stroke="none")


def draw_professional(r, J, P):
    b0, b1, t1 = J["b0"], J["b1"], J["t1"]
    bw, tw = P["bw"], P["tw"]
    part(r, J, "body")
    r.poly(hull(J, P, P["rr"], b0 + 3), "$icing")
    tier_pro(r, -bw, bw, b1, b0 + 3, P, 7)
    for k in range(7):
        x = -bw * 0.6 + k * bw * 0.2
        r.ellipse(x, b0 - 9, P["dot"], P["dot"], "$berry", stroke="none")
    tier_pro(r, -tw, tw, t1, b1, P, 5)
    part(r, J, "board")
    bwd, bh = P["board_w"], P["board_h"]
    r.rrect(-bwd, -bh, bwd * 2, bh, 2, "$board")
    r.poly([(bwd * 0.6, -bh + 1), (bwd - 1.5, -bh + 1), (bwd - 1.5, -1), (bwd * 0.6, -1)], "$board.shade",
           stroke="none")
    candle_part(r, J, P, 1, 3, 9, 3)
    part(r, J, "prop")
    by = J["prop"][1] + 1
    for cx in candles_x(P):
        r.path(flame_path(cx, by, P["fw"], P["fh"]), "$flame")
        r.path(flame_path(cx, by - 1, P["fw"] * 0.5, P["fh"] * 0.55), "$flame_core", stroke="none")
    r.draw("out")
    r.draw()


COLOURS = {
    "rounded": {"icing": "#ff8fa3", "frosting": "#fff3dc", "berry": "#e8443a", "candle": "#3d8bff",
                "stripe": "#ffffff", "flame": "#ff7a2e", "flame_core": "#ffd23f", "board": "#b8c4d2",
                "line": "#5a1626"},
    "simple": {"icing": "#ff8fa3", "frosting": "#fff3dc", "berry": "#e8443a", "candle": "#3d8bff",
               "stripe": "#ffffff", "flame": "#ff9a2e", "flame_core": "#ffd23f", "board": "#b8c4d2",
               "line": "#8a2a3e"},
    "professional": {"icing": "#e08a99", "frosting": "#f8efdc", "berry": "#c94a3f", "candle": "#3a7cc4",
                     "stripe": "#ffffff", "flame": "#d9843a", "flame_core": "#e2b843", "board": "#c4cad1",
                     "line": "#5a373d"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SHAPE = {"rounded": "soft rounded", "simple": "straight-cut", "professional": "realistic"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Birthday cake", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("lit", {"prop": {"swap": "plain"}})
    r.state("out", {"prop": {"swap": "out"}})
    r.glow(J["glow"], P["dx"] + P["fw"] * 1.6, GLOW[style], states=("lit",), rays=GLOW_RAYS[style],
           parent="body", z=-5)
    r.data["description"] = (f"{style.capitalize()} birthday cake, side view: two {SHAPE[style]} pink tiers with "
                             "cream drip icing and red berry dots on a cake board, three striped blue candles; "
                             "states lit (flames, glow) / out.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2",
                                                  "birthday_cake"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"birthday_cake-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
