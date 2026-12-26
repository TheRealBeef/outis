#!/usr/bin/env python3
"""Sailboat in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the waterline; draws the hull) + prop (mast, sails and pennant, pivot at the
  mast foot) + leaf (the wave line) + deck (drawing-less mount point on the deck), the same in every style; the
  built-in ``sail`` clip (its default motion, items row) bobs and rocks the hull about the waterline, sways the
  sails and keeps the wave line level as it rolls by;
- ``PROPS``: proportions per style (hull length / depth, mast height, wave thickness);
- ``draw_<style>(r, J, P)``: that style's own shapes (plus the ``furled`` drawing of the prop);
- ``build(style)``: skeleton + drawing + metadata + states (sailing / furled) + the hull colour variants.

    python scripts/dev/assets/items/sailboat.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/sailboat.py --style simple --save

Styles differ by shape language: rounded = one fat soft hull, bellied blob sails on a thick pill mast, a thick
round-capped wave, flat fills; simple = a straight-sided trapezoid hull and straight triangle sails cut like
card, each with one straight-chord shade, a faceted (mitred) wave; professional = a long low hull with a sheer
line and an overhanging bow, a cabin with windows, a boom under a tall slim mainsail, a hard shade under the
hull and a gloss streak, a thin smooth wave.
Water craft float: no ground shadow (items row), the wave line's lowest point stands on y 0.

Rig coords: y down, facing right (bow right), waterline y 0 before r.ground() moves the wave's bottom to y 0.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, ribbon, thick  # noqa: E402

META = dict(id="sailboat", name="sailboat", emoji="26F5", group="travel_places", subgroup="transport-water",
            tags=["sailboat", "boat", "sail", "yacht", "dinghy", "sailing", "water", "sea", "transport"],
            kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=1,
            aliases=["sailing boat", "yacht", "sail boat", "dinghy"])

SKELETON = {"body": (None, "body", 0), "prop": ("body", "prop", -1), "leaf": ("body", "leaf", 2),
            "deck": ("body", None, 1)}

PROPS = {
    "rounded": {"L": 156, "D": 34, "mast": 140, "mx": -6, "ww": 11, "amp": 4.0, "lam": 64},
    "simple": {"L": 160, "D": 30, "mast": 146, "mx": -6, "ww": 9, "amp": 5.0, "lam": 56},
    "professional": {"L": 172, "D": 26, "mast": 160, "mx": -8, "ww": 6, "amp": 3.5, "lam": 52},
}
REAL_H = 620


def joints(P):
    return {"body": (0, 0), "prop": (P["mx"], -P["D"]), "leaf": (0, 6), "deck": (P["mx"] + 30, -P["D"])}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def wave_centre(x0, x1, y, amp, lam, step=3.0):
    out = []
    n = max(2, int((x1 - x0) / step))
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / n
        out.append((round(x, 2), round(y + amp * math.sin(math.tau * (x - x0) / lam + math.pi / 2), 2)))
    return out


def quad(a, c, b, n=10):
    """Points of a quadratic curve a -> b with control c (a excluded)."""
    return [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
             (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]) for t in (i / n for i in range(1, n + 1))]


def draw_rounded(r, J, P):
    L, D, M, mx = P["L"], P["D"], P["mast"], P["mx"]
    s, b = -L / 2, L / 2
    part(r, J, "body")
    hull = [(s - 2, -D - 1), (s + 50, -D), (b - 30, -D - 3), (b + 4, -D - 10), (b - 18, -6), (b - 46, 5),
            (s + 18, 5), (s + 4, -6)]
    r.poly(even(fillet(hull, 12, 5), 3), "$hull", smooth=True)
    stripe = [(s + 9, -D + 8), (b - 30, -D + 5), (b - 10, -D + 1), (b - 14, -D + 8), (b - 30, -D + 12),
              (s + 11, -D + 15)]
    r.poly(even(fillet(stripe, 3, 3), 2.5), "$stripe", smooth=True, stroke="none")
    part(r, J, "deck")
    part(r, J, "prop")
    top = -D - M
    tuck = -D + 8
    main = [(mx - 3, top + 18), (mx - 3, tuck)] + [(mx - 66, tuck)] + quad((mx - 66, tuck), (mx - 64, top + 60),
                                                                          (mx - 3, top + 18), 10)[:-1]
    r.poly(even(fillet(main, 9, 4), 3), "$sail", smooth=True)
    jib = [(mx + 34, top + 46), (b - 8, -D - 6), (mx + 34, tuck)]
    jib = [jib[0]] + quad(jib[0], (b + 6, top + 90), jib[1], 10) + [jib[2]]
    r.poly(even(fillet(jib, 8, 4), 3), "$sail", smooth=True)
    r.poly(even(fillet([(mx, top + 1), (mx - 30, top + 9), (mx, top + 17)], 4, 3), 2.5), "$hull", smooth=True)
    r.capsule((mx, top), (mx, -D + 6), 4.5, fill="$mast")
    r.draw("furled")
    r.poly(even(fillet([(mx, top + 1), (mx - 30, top + 9), (mx, top + 17)], 4, 3), 2.5), "$hull", smooth=True)
    r.capsule((mx, top), (mx, -D + 6), 4.5, fill="$mast")
    r.capsule((mx - 4, -D - 9), (mx - 62, -D - 7), 8, 7, fill="$sail")
    r.draw()
    part(r, J, "leaf")
    r.poly(even(thick(wave_centre(s - 22, b + 22, 6, P["amp"], P["lam"]), P["ww"]), 3), "$wave", smooth=True)


def draw_simple(r, J, P):
    L, D, M, mx = P["L"], P["D"], P["mast"], P["mx"]
    s, b = -L / 2, L / 2
    part(r, J, "body")
    hull = [(s, -D), (b - 26, -D - 2), (b + 4, -D - 10), (b - 26, 2), (s + 14, 2)]
    hull = fillet(hull, [3, 2, 3, 4, 3], 3)
    r.poly(hull, "$hull")
    stripe = [(s + 6, -D + 6), (b - 18, -D + 3), (b - 12, -D + 9), (s + 8, -D + 13)]
    r.poly(stripe, "$stripe", stroke="none")
    _, dark = chord_split(hull, (s + 40, 8), (b + 10, -D + 2), least=5)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    part(r, J, "deck")
    part(r, J, "prop")
    top = -D - M
    tuck = -D + 8
    main = fillet([(mx - 3, top + 16), (mx - 3, tuck), (mx - 68, tuck)], [2, 0, 3], 3)
    r.poly(main, "$sail")
    _, dark = chord_split(main, (mx - 40, tuck + 4), (mx + 2, -D - 46), least=5)
    if dark:
        r.poly(dark, "$sail.shade", stroke="none")
    jib = fillet([(mx + 3, top + 32), (b - 12, -D - 6), (mx + 3, tuck)], [2, 3, 0], 3)
    r.poly(jib, "$sail")
    _, dark = chord_split(jib, (mx + 20, tuck + 4), (b - 4, -D - 26), least=5)
    if dark:
        r.poly(dark, "$sail.shade", stroke="none")
    r.poly([(mx, top + 1), (mx - 30, top + 8), (mx, top + 15)], "$hull")
    r.rect(mx - 4, top, 8, M + 6, "$mast", r=1)
    r.draw("furled")
    r.poly([(mx, top + 1), (mx - 30, top + 8), (mx, top + 15)], "$hull")
    r.rect(mx - 4, top, 8, M + 6, "$mast", r=1)
    r.poly(fillet([(mx - 2, -D - 18), (mx - 62, -D - 14), (mx - 62, -D - 2), (mx - 2, -D - 2)], 1.5, 2), "$sail")
    r.draw()
    part(r, J, "leaf")
    r.poly(thick(wave_centre(s - 22, b + 22, 6, P["amp"], P["lam"], step=P["lam"] / 4), P["ww"], join="mitre"),
           "$wave")


def draw_professional(r, J, P):
    L, D, M, mx = P["L"], P["D"], P["mast"], P["mx"]
    s, b = -L / 2, L / 2
    part(r, J, "body")
    sheer = [(s, -D + 2)] + quad((s, -D + 2), (0, -D + 6), (b, -D - 8), 12)
    keel = [(b - 26, 2), (s + 22, 3), (s + 4, -4)]
    hull = sheer + quad(sheer[-1], (b - 10, -14), keel[0], 6) + keel[1:]
    r.poly(even(fillet(hull, 2.5, 3), 3), "$hull", smooth=True)
    r.poly(fillet([(mx - 40, -D + 2), (mx - 36, -D - 10), (mx + 20, -D - 10), (mx + 30, -D + 2)], 2.5, 3),
           "$sail")
    r.poly([(mx - 30, -D - 6), (mx - 10, -D - 6), (mx - 10, -D - 2), (mx - 31, -D - 2)], "$glass", stroke="none")
    r.poly([(mx - 4, -D - 6), (mx + 16, -D - 6), (mx + 19, -D - 2), (mx - 4, -D - 2)], "$glass", stroke="none")
    boot = [(s + 8, -7), (b - 30, -6)] + quad((b - 30, -5), (b - 16, -6), (b - 14, -10), 3) + \
        quad((b - 14, -10), (b - 17, -1), (b - 26, -1), 3) + [(s + 12, -3)]
    r.poly(boot, "$stripe", stroke="none")
    r.poly([(s + 12, -1), (b - 26, 0), (b - 28, 2), (s + 22, 3)], "$hull.shade", stroke="none")
    r.poly(ribbon(even([(s + 22, -D + 5), (s + 60, -D + 4), (s + 92, -D + 1)], 3, False), 3.2, 1.2, tip=2),
           "$hull.light", smooth=True, stroke="none")
    part(r, J, "deck")
    part(r, J, "prop")
    top = -D - M
    boom_y = -D - 16
    main = [(mx - 2, top + 12), (mx - 2, boom_y - 2), (mx - 72, boom_y - 2)] + \
        quad((mx - 72, boom_y - 2), (mx - 50, top + 66), (mx - 2, top + 12), 10)[:-1]
    r.poly(even(main, 3), "$sail", smooth=True)
    r.poly(ribbon(even([(mx - 4, top + 24), (mx - 6, top + 80), (mx - 8, boom_y - 4)], 3, False), 2.0, 7.0),
           "$sail.shade", smooth=True, stroke="none")
    jib = [(mx + 2, top + 30)] + quad((mx + 2, top + 30), (b - 30, top + 80), (b - 12, -D - 1), 10) + \
        [(mx + 10, -D - 16)]
    r.poly(even(jib, 3), "$sail", smooth=True)
    r.poly(ribbon(even([(mx + 12, -D - 19), (mx + 50, -D - 14), (b - 12, -D - 10)], 3, False), 5.0, 1.5),
           "$sail.shade", smooth=True, stroke="none")
    r.poly([(mx, top + 1), (mx - 24, top + 6), (mx, top + 11)], "$hull")
    r.rect(mx - 2, top, 4, M + 10, "$mast", r=1)
    r.rect(mx - 74, boom_y - 3, 76, 4, "$mast", r=1.5)
    r.draw("furled")
    r.poly([(mx, top + 1), (mx - 24, top + 6), (mx, top + 11)], "$hull")
    r.rect(mx - 2, top, 4, M + 10, "$mast", r=1)
    r.rect(mx - 74, boom_y - 3, 76, 4, "$mast", r=1.5)
    r.poly(even(fillet([(mx - 4, boom_y - 12), (mx - 64, boom_y - 8), (mx - 64, boom_y - 2), (mx - 4, boom_y - 2)],
                       3, 3), 2.5), "$sail", smooth=True)
    r.poly([(mx - 14, boom_y - 11), (mx - 11, boom_y - 11), (mx - 11, boom_y - 3), (mx - 14, boom_y - 3)],
           "$sail.shade", stroke="none")
    r.poly([(mx - 40, boom_y - 10), (mx - 37, boom_y - 10), (mx - 37, boom_y - 3), (mx - 40, boom_y - 3)],
           "$sail.shade", stroke="none")
    r.draw()
    part(r, J, "leaf")
    r.poly(even(thick(wave_centre(s - 18, b + 18, 6, P["amp"], P["lam"]), P["ww"]), 3), "$wave", smooth=True)


COLOURS = {
    "rounded": {"hull": "#e8443a", "sail": "#fff3dc", "stripe": "#fff3dc", "mast": "#c98a4b", "wave": "#3d8bff",
                "line": "#5a1410"},
    "simple": {"hull": "#e8443a", "sail": "#fff3dc", "stripe": "#fff3dc", "mast": "#c98a4b", "wave": "#3d8bff",
               "line": "#8e2a22"},
    "professional": {"hull": "#c94a3f", "sail": "#f8efdc", "stripe": "#f8efdc", "mast": "#975f3c",
                     "wave": "#3a7cc4", "glass": "#2c4c7c", "line": "#521e19"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"), "professional": ("#3a7cc4", "#173250")},
    "yellow": {"rounded": ("#ffd23f", "#5a4510"), "simple": ("#ffd23f", "#8c6512"), "professional": ("#e2b843", "#5a4518")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"), "professional": ("#4e9a58", "#1f3e23")},
    "white": {"rounded": ("#f4f6f8", "#2e3a4a"), "simple": ("#f4f6f8", "#4a5566"), "professional": ("#eef0f2", "#2c3440")},
}
STRIPE_ON_WHITE = {"rounded": "#3d8bff", "simple": "#3d8bff", "professional": "#3a7cc4"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one fat soft hull, bellied blob sails on a thick pill mast, a thick round wave",
        "simple": "a straight-sided hull and straight triangle sails cut like card, each with a chord shade, a "
                  "faceted wave",
        "professional": "a long low hull with an overhanging bow and a cabin, a boom under a tall slim mainsail, a "
                        "hard shade under the hull and a gloss streak, a thin smooth wave"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sailboat", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    r.ground()
    from src.gallery.visuals import rigs as R
    x0, y0, x1, y1 = R.bounds(R.validate_rig(r.data)[0])
    k = REAL_H / (y1 - y0)
    r.asset(style=style, size_cm={"h": REAL_H, "w": round((x1 - x0) * k)}, **META)
    r.view("side", {})
    r.state("sailing", {"prop": {"swap": "plain"}})
    r.state("furled", {"prop": {"swap": "furled"}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        cols = {"hull": fill, "line": ink}
        if name == "white":
            cols["stripe"] = STRIPE_ON_WHITE[style]
        r.variant("colour", name, colours=cols)
    r.data["description"] = (f"{style.capitalize()} sailboat afloat on a wave line (bow right): {LOOK[style]}; red "
                             f"hull, colour variants {', '.join(VARIANTS)}; states sailing / furled; part deck = "
                             f"where a passenger stands; sail = bobs and rocks, sails sway, the wave rolls by.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4", "sailboat"),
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
        sheet.save(os.path.join(a.out, f"sailboat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
