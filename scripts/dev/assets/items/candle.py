#!/usr/bin/env python3
"""Candle in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the dish holder with its ring handle) + wax (the candle, standing in the
  holder's socket) + wick (dark, sticks out of the wax top) + prop (std prop: the flame, joint at the wick: lit
  drawing / empty "out") + glow (lit state only), the same in every style;
- ``PROPS``: proportions per style (dish, socket, wax, wick, flame, handle);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states lit / out.

    python scripts/dev/assets/items/candle.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/candle.py --style simple --save

Styles differ by shape language: rounded = a chunky soft pillar with a round melted lip, a soft dish hull with a
C-blob handle, a plump teardrop flame, a soft shade band down the right; simple = a straight-sided block candle
with a cut top, a trapezoid dish with a squared handle, a faceted flame, one straight-chord shade;
professional = a slim real-ratio candle, a flat brass dish with a ring handle, hard shade strip
on the right + white gloss streak on the left.

Rig coords: y down, ground at y 0 (the dish foot), x 0 under the candle; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent  # noqa: E402

META = dict(id="candle", name="candle", emoji="1F56F FE0F", group="objects", subgroup="light & video",
            tags=["candle", "candlelight", "flame", "light", "wax", "candlestick"], kind="object",
            template="object_rigid", size_cm={"h": 18, "w": 15}, drawn="side", main="wax", tier=1,
            aliases=["candlelight", "candlestick"])

SKELETON = {"body": (None, 0, "body"), "wax": ("body", -1, None), "wick": ("wax", -2, None),
            "prop": ("wax", 1, "prop")}

PROPS = {
    "rounded": {"dw": 50, "dh": 14, "sw": 27, "sh": 12, "ww": 22, "wh": 84, "kh": 11, "fw": 14, "fh": 36,
                "hr": 19, "hh": 11},
    "simple": {"dw": 50, "dh": 12, "sw": 25, "sh": 12, "ww": 20, "wh": 88, "kh": 10, "fw": 13, "fh": 34,
               "hr": 16, "hh": 8},
    "professional": {"dw": 50, "dh": 8, "sw": 18, "sh": 12, "ww": 14, "wh": 98, "kh": 9, "fw": 9.5, "fh": 28,
                     "hr": 13, "hh": 8},
}


def joints(P):
    socket_top = -P["dh"] - P["sh"] + 2
    wax_top = socket_top - P["wh"]
    wick_top = wax_top - P["kh"]
    return {"body": (0, 0), "wax": (0, socket_top + 6), "wick": (0, wax_top), "prop": (0, wick_top + 3),
            "socket_top": socket_top, "wax_top": wax_top, "wick_top": wick_top,
            "handle": (P["dw"] + P["hr"] * 0.55, -P["dh"] * 0.55),
            "glow": (0, wick_top - P["fh"] * 0.35)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ring(cx, cy, ro, ri, a_open=180.0, gap=70.0, n=28):
    """A C-shaped ring (outer radius ro, hole ri) open towards a_open (degrees) by ``gap``: points for poly."""
    a0, a1 = a_open + gap / 2, a_open + 360 - gap / 2
    outer = [(cx + ro * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
              cy + ro * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]
    inner = [(cx + ri * math.cos(math.radians(a1 - (a1 - a0) * k / n)),
              cy + ri * math.sin(math.radians(a1 - (a1 - a0) * k / n))) for k in range(n + 1)]
    return [(round(x, 2), round(y, 2)) for x, y in outer + inner]


def flame_path(cx, by, fw, fh):
    tip = by - fh
    return (f"M {cx} {tip} C {cx + fw * 0.45} {tip + fh * 0.3} {cx + fw * 1.2} {by - fh * 0.45} {cx + fw} "
            f"{by - fh * 0.2} C {cx + fw * 0.8} {by + 1} {cx - fw * 0.8} {by + 1} {cx - fw} {by - fh * 0.2} "
            f"C {cx - fw * 1.2} {by - fh * 0.45} {cx - fw * 0.45} {tip + fh * 0.3} {cx} {tip} Z")


def draw_rounded(r, J, P):
    dw, dh, sw, sh, ww = P["dw"], P["dh"], P["sw"], P["sh"], P["ww"]
    st, wt, kt = J["socket_top"], J["wax_top"], J["wick_top"]
    hx, hy = J["handle"]
    part(r, J, "body")
    r.rrect(-dw, -dh, dw * 2, dh, dh * 0.5, "$brass")
    r.poly(ring(dw + P["hr"] - 6, -P["hr"] + 2, P["hr"], P["hh"], a_open=180, gap=110), "$brass", smooth=True)
    r.rrect(-sw, st, sw * 2, sh + 4, 7, "$brass")
    part(r, J, "wax")
    r.path(f"M {-ww} {st + 4} L {-ww} {wt + 10} C {-ww} {wt + 2} {-ww + 6} {wt} {-ww + 12} {wt + 3} "
           f"C {-4} {wt + 6} {4} {wt + 6} {ww - 12} {wt + 3} C {ww - 6} {wt} {ww} {wt + 2} {ww} {wt + 10} "
           f"L {ww} {st + 4} Z", "$wax")
    r.path(f"M {ww * 0.35} {wt + 9} C {ww * 0.62} {wt + 8} {ww - 5} {wt + 9} {ww - 5} {wt + 16} L {ww - 5} {st + 2} "
           f"L {ww * 0.35} {st + 2} Z", "$wax.shade", stroke="none")
    part(r, J, "wick")
    r.capsule([0, wt + 4], [0.5, kt + 2], 2.6, 2.4, "$wick")
    part(r, J, "prop")
    by = J["prop"][1] + 4
    r.path(flame_path(0, by, P["fw"], P["fh"]), "$flame")
    r.path(flame_path(0, by - 2, P["fw"] * 0.5, P["fh"] * 0.55), "$flame_core", stroke="none")
    r.draw("out")
    r.draw()


def facet_flame(cx, by, fw, fh):
    tip = by - fh
    return [(cx, tip), (cx + fw * 0.55, tip + fh * 0.3), (cx + fw, by - fh * 0.38), (cx + fw * 0.8, by - fh * 0.08),
            (cx + fw * 0.3, by + 1), (cx - fw * 0.3, by + 1), (cx - fw * 0.8, by - fh * 0.08),
            (cx - fw, by - fh * 0.38), (cx - fw * 0.55, tip + fh * 0.3)]


def draw_simple(r, J, P):
    dw, dh, sw, sh, ww = P["dw"], P["dh"], P["sw"], P["sh"], P["ww"]
    st, wt, kt = J["socket_top"], J["wax_top"], J["wick_top"]
    hx, hy = J["handle"]
    part(r, J, "body")
    dish = [(-dw, -dh), (dw, -dh), (dw - 6, 0), (-dw + 6, 0)]
    r.poly(dish, "$brass")
    ho, hi = P["hr"], P["hh"]
    r.poly([(hx - ho - 4, hy - ho), (hx + ho - 3, hy - ho), (hx + ho, hy - ho + 3), (hx + ho, hy + 2),
            (hx + ho - 5, hy + 6), (hx - 2, hy + 6), (hx - 2, hy + 6 - (ho - hi) * 0.9),
            (hx + hi - 2, hy + 6 - (ho - hi) * 0.9), (hx + hi - 2, hy - hi), (hx - ho - 4, hy - hi)], "$brass")
    sock = [(-sw, st), (sw, st), (sw, -dh + 1), (-sw, -dh + 1)]
    r.poly(sock, "$brass")
    _, dark = chord_split(dish, (dw * 0.1, 0), (dw * 0.6, -dh), least=4)
    if dark:
        r.poly(dark, "$brass.shade", stroke="none")
    part(r, J, "wax")
    wax = [(-ww, st + 4), (-ww, wt + 2), (-ww + 3, wt), (ww - 3, wt), (ww, wt + 2), (ww, st + 4)]
    r.poly(wax, "$wax")
    _, dark = chord_split(wax, (ww * 0.15, st + 4), (ww * 0.45, wt + 6), least=5)
    if dark:
        r.poly(dark, "$wax.shade", stroke="none")
    part(r, J, "wick")
    r.poly([(-2.6, wt + 4), (2.6, wt + 4), (2.2, kt + 1), (-2.2, kt + 1)], "$wick")
    part(r, J, "prop")
    by = J["prop"][1] + 4
    r.poly(facet_flame(0, by, P["fw"], P["fh"]), "$flame")
    r.poly(facet_flame(0, by - 2, P["fw"] * 0.5, P["fh"] * 0.55), "$flame_core", stroke="none")
    r.draw("out")
    r.draw()


def draw_professional(r, J, P):
    dw, dh, sw, sh, ww = P["dw"], P["dh"], P["sw"], P["sh"], P["ww"]
    st, wt, kt = J["socket_top"], J["wax_top"], J["wick_top"]
    hx, hy = J["handle"]
    part(r, J, "body")
    r.path(f"M {-dw} {-dh + 3} Q {-dw} {-dh} {-dw + 4} {-dh} L {dw - 4} {-dh} Q {dw} {-dh} {dw} {-dh + 3} "
           f"L {dw - 8} -1 Q {dw - 9} 0 {dw - 11} 0 L {-dw + 11} 0 Q {-dw + 9} 0 {-dw + 8} -1 Z", "$brass")
    r.poly(ring(hx, -P["hr"] + 1, P["hr"], P["hh"], a_open=180, gap=80, n=36), "$brass", smooth=True)
    r.path(f"M {-sw} {-dh + 1} L {-sw + 2} {st + 2} Q {-sw + 2} {st} {-sw + 4} {st} L {sw - 4} {st} "
           f"Q {sw - 2} {st} {sw - 2} {st + 2} L {sw} {-dh + 1} Z", "$brass")
    r.poly([(sw * 0.4, st + 1), (sw - 3, st + 1), (sw - 1.5, -dh), (sw * 0.45, -dh)], "$brass.shade", stroke="none")
    r.poly([(dw * 0.45, -dh + 1), (dw - 2, -dh + 1), (dw - 9, -1.5), (dw * 0.4, -1.5)], "$brass.shade",
           stroke="none")
    part(r, J, "wax")
    r.path(f"M {-ww} {st + 4} L {-ww} {wt + 3} Q {-ww} {wt} {-ww + 3} {wt} L {ww - 3} {wt} Q {ww} {wt} {ww} {wt + 3} "
           f"L {ww} {st + 4} Z", "$wax")
    r.poly([(ww * 0.4, wt + 1), (ww - 1, wt + 1), (ww - 1, st + 3), (ww * 0.4, st + 3)], "$wax.shade", stroke="none")
    r.ellipse(-ww * 0.45, wt + P["wh"] * 0.42, 1.8, P["wh"] * 0.2, "#ffffff", stroke="none")
    part(r, J, "wick")
    r.capsule([0, wt + 3], [0.5, kt + 1.5], 1.6, 1.4, "$wick")
    part(r, J, "prop")
    by = J["prop"][1] + 3
    r.path(flame_path(0, by, P["fw"], P["fh"]), "$flame")
    r.path(flame_path(0, by - 2, P["fw"] * 0.5, P["fh"] * 0.55), "$flame_core", stroke="none")
    r.draw("out")
    r.draw()


COLOURS = {
    "rounded": {"wax": "#fff3dc", "brass": "#f0b040", "wick": "#5d4037",
                "flame": "#ff7a2e", "flame_core": "#ffd23f", "line": "#5a3e1a"},
    "simple": {"wax": "#fff3dc", "brass": "#f0b040", "wick": "#5d4037",
               "flame": "#ff9a2e", "flame_core": "#ffd23f", "line": "#8a6232"},
    "professional": {"wax": "#f8efdc", "brass": "#e2b843", "wick": "#5a4a3a",
                     "flame": "#d9843a", "flame_core": "#f2d26a", "line": "#634e2c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SHAPE = {"rounded": "chunky soft", "simple": "straight-sided", "professional": "slim"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Candle", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("lit", {"prop": {"swap": "plain"}})
    r.state("out", {"prop": {"swap": "out"}})
    r.glow(J["glow"], P["fw"] * 1.7, GLOW[style], states=("lit",), rays=GLOW_RAYS[style], parent="body", z=-5)
    r.data["description"] = (f"{style.capitalize()} candle, side view: a {SHAPE[style]} cream wax candle in a "
                             "brass dish holder with a ring handle; states lit (flame, glow) / out (wick only).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2",
                                                  "candle"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"candle-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
