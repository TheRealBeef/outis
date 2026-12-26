#!/usr/bin/env python3
"""Evergreen tree (spruce / fir) in rounded / simple / professional from one shared structure
(Manual/Agent/Guides/Making assets prompt): SKELETON, PROPS per style, one shared tier layout (TIERS),
draw_<style>(r, J, P), build(style). Three stacked needle tiers on a short trunk; each tier is its own stem
part, so the top sways most. States plain (green) / snowy (snow on each tier's shoulders and the tip).

    python scripts/dev/assets/items/evergreen_tree.py                        # every style: check sheets
    python scripts/dev/assets/items/evergreen_tree.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the trunk. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="evergreen_tree", name="evergreen tree", emoji="1F332", tier=1, group="animals_nature",
            subgroup="plant-other", tags=["tree", "evergreen", "pine", "fir", "spruce", "conifer", "plant", "nature",
                                          "forest", "winter"],
            kind="plant", template="plant", size_cm=1200, drawn="side", main="leaf",
            aliases=["pine tree", "fir tree", "spruce", "conifer", "fir"])

SKELETON = {
    "roots": (None, -1, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 2, 0.1),
    "stem_3": ("stem_2", 3, 0.2), "stem_4": ("stem_3", 4, 0.3),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "stem_4": "stem_4"}
TIER_PARTS = ("stem_2", "stem_3", "stem_4")

PROPS = {
    "rounded": {"H": 160, "T": 24, "W": 62, "tw": 9, "bw": 11, "flare": 20},
    "simple": {"H": 168, "T": 24, "W": 58, "tw": 7, "bw": 9, "flare": 17},
    "professional": {"H": 180, "T": 26, "W": 52, "tw": 5, "bw": 7.5, "flare": 14},
}

TIERS = {"stem_2": (0.0, 0.56, 1.0), "stem_3": (0.3, 0.8, 0.78), "stem_4": (0.56, 1.0, 0.54)}


def tiers(P):
    """Each tier as (half width, base y, top y) in rig px."""
    H, T = P["H"], P["T"]
    C = H - T
    return {pid: (w * P["W"], -(T + b * C), -(T + t * C)) for pid, (b, t, w) in TIERS.items()}


def joints(P):
    tt = tiers(P)
    J = {"roots": (0, 0), "stem_1": (0, -8)}
    for pid, (w, base, top) in tt.items():
        J[pid] = (0, base - 2)
    return J


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def edge_x(w, base, top, y):
    """Half width of a tier's straight sides at height y."""
    return max(0.0, (y - top) / (base - top) * w)


def snow_band(w, base, top, y0, y1, inset, waves=3, dip=3.0):
    """Points clockwise from the upper left."""
    pts = []
    if y0 <= top + inset * 2:
        pts.append((0.0, top + inset * 2.2))
    else:
        pts += [(-(edge_x(w, base, top, y0) - inset * 1.5), y0), ((edge_x(w, base, top, y0) - inset * 1.5), y0)]
    xr = edge_x(w, base, top, y1) - inset * 1.5
    pts.append((xr, y1))
    n = waves * 2
    for i in range(1, n):
        x = xr - 2 * xr * i / n
        pts.append((x, y1 + (dip if i % 2 else -dip * 0.3)))
    pts.append((-xr, y1))
    return pts


def snow_cut(tt, pid):
    """Where each tier's snow lies: just above the next tier's base edge (hidden under it) down to a third of
    the visible band; the top tier gets a cap on its tip."""
    w, base, top = tt[pid]
    i = TIER_PARTS.index(pid)
    if i == len(TIER_PARTS) - 1:
        return top, top + (base - top) * 0.42
    nb = tt[TIER_PARTS[i + 1]][1]
    return nb - 6, nb + (base - nb) * 0.38


def r_tier(w, base, top, bulge):
    return even(fillet([(-w, base), (0, top), (w, base), (0, base + bulge)], [9, 7, 9, 30]), 3)


def draw_rounded(r, J, P):
    tt = tiers(P)
    fl, bw, tw = P["flare"], P["bw"], P["tw"]
    part(r, J, "roots").poly(even(fillet([(-fl, 0), (-bw, -12), (bw, -12), (fl, 0)], [3, 6, 6, 3]), 3), "$bark",
                             smooth=True)
    top = tt["stem_2"][1] - 16
    part(r, J, "stem_1").poly(even(fillet([(-bw, -4), (-tw, top), (tw, top), (bw, -4)], [3, 5, 5, 3]), 3),
                              "$bark", smooth=True)
    r.poly([(bw - 8, -6), (tw - 6.5, top + 6), (tw - 1.5, top + 6), (bw - 2, -6)], "$bark.shade", stroke="none")
    for pid in TIER_PARTS:
        w, base, tp = tt[pid]
        part(r, J, pid).poly(r_tier(w, base, tp, 5), "$leaf", smooth=True)
        _r_shade(r, w, base, tp)
        r.draw("snow")
        r.poly(r_tier(w, base, tp, 5), "$leaf", smooth=True)
        _r_shade(r, w, base, tp)
        y0, y1 = snow_cut(tt, pid)
        r.poly(even(fillet(snow_band(w, base, tp, y0, y1, 3.5, dip=3.5), 3), 2), "$snow", smooth=True,
               stroke="none")
        r.draw()


def _r_shade(r, w, base, tp):
    """One soft shade area on the lower right of a tier (stroke none, an outline width inside)."""
    inner = [(x, y) for x, y in r_tier(w - 6, base - 4, tp + 10, 3)]
    _, dark = chord_split(inner, (-0.35 * w, base + 4), (w * 0.9, base - (base - tp) * 0.62), least=5)
    if dark:
        r.poly(dark, "$leaf.shade", stroke="none")


def s_tier(w, base, top):
    return fillet([(-w, base), (0, top), (w, base)], [2.5, 1.5, 2.5], n=2)


def draw_simple(r, J, P):
    tt = tiers(P)
    fl, bw, tw = P["flare"], P["bw"], P["tw"]
    part(r, J, "roots").poly([(-fl, 0), (-bw + 1, -11), (bw - 1, -11), (fl, 0)], "$bark")
    r.poly([(bw - 4, -11), (bw - 1, -11), (fl, 0), (fl - 7, 0)], "$bark.shade", stroke="none")
    top = tt["stem_2"][1] - 16
    part(r, J, "stem_1").poly([(-bw, -4), (-tw, top), (tw, top), (bw, -4)], "$bark")
    r.poly([(tw - 4, top), (tw, top), (bw, -4), (bw - 5, -4)], "$bark.shade", stroke="none")
    for pid in TIER_PARTS:
        w, base, tp = tt[pid]
        part(r, J, pid)
        for name in (None, "snow"):
            r.draw(name)
            pts = s_tier(w, base, tp)
            r.poly(pts, "$leaf")
            _, dark = chord_split(pts, (-0.25 * w, base + 2), (w * 0.75, base - (base - tp) * 0.78), least=6)
            if dark:
                r.poly(dark, "$leaf.shade", stroke="none")
            if name:
                y0, y1 = snow_cut(tt, pid)
                r.poly(snow_band(w, base, tp, y0, y1, 3, waves=3, dip=3), "$snow", stroke="none")
        r.draw()


def p_tier(w, base, top, tips=5, notch=6.0):
    pts = [(0.0, top)]
    pts.append((w, base + 2))
    for k in range(1, tips * 2):
        x = w - 2 * w * k / (tips * 2)
        pts.append((x, base - notch if k % 2 else base + 1))
    pts.append((-w, base + 2))
    return pts


def draw_professional(r, J, P):
    tt = tiers(P)
    fl, bw, tw = P["flare"], P["bw"], P["tw"]
    part(r, J, "roots").path(f"M{-fl},0 C{-fl + 6},-2 {-bw},-5 {-bw + 1},-12 L{bw - 1},-12 C{bw},-5 {fl - 6},-2 "
                             f"{fl},0 Z", "$bark")
    top = tt["stem_2"][1] - 18
    part(r, J, "stem_1").poly([(-bw, -4), (-tw, top), (tw, top), (bw, -4)], "$bark")
    r.poly([(tw - 2.5, top), (tw, top), (bw, -4), (bw - 3.5, -4)], "$bark.shade", stroke="none")
    for pid in TIER_PARTS:
        w, base, tp = tt[pid]
        part(r, J, pid)
        for name in (None, "snow"):
            r.draw(name)
            r.poly(p_tier(w, base, tp), "$leaf.shade")
            lit = [(x - 2.2, y) for x, y in p_tier(w * 0.8, base - 6, tp + 8, notch=5)]
            r.poly(lit, "$leaf", stroke="none")
            if pid == "stem_4":
                h = base - tp
                r.poly([(-w * 0.08, tp + h * 0.2), (-w * 0.05, tp + h * 0.24), (-w * 0.42, tp + h * 0.8),
                        (-w * 0.5, tp + h * 0.78)], "$leaf.light", stroke="none")
            if name:
                y0, y1 = snow_cut(tt, pid)
                r.poly(snow_band(w * 0.9, base, tp, y0, y1, 2.5, waves=4, dip=2.5), "$snow", stroke="none")
        r.draw()


COLOURS = {
    "rounded": {"leaf": "#2fae5e", "bark": "#a0623a", "snow": "#ffffff", "line": "#123f22"},
    "simple": {"leaf": "#35a862", "bark": "#c98a4b", "snow": "#f6f9ff", "line": "#1f6239"},
    "professional": {"leaf": "#3a8250", "bark": "#975f3c", "snow": "#f4f7fb", "line": "#173420"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "three soft rounded tiers with a bulging hem on a chunky trunk",
        "simple": "three cut-card triangles with chord shades on a straight post",
        "professional": "a slim spruce of three tiers with drooping bough tips, shaded undersides and a gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Evergreen tree", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("plain", {pid: {"swap": "plain"} for pid in TIER_PARTS})
    r.state("snowy", {pid: {"swap": "snow"} for pid in TIER_PARTS})
    r.data["description"] = (f"{style.capitalize()} evergreen tree (spruce / fir), side view: {LOOK[style]}; still "
                             "roots, trunk (stem_1), tiers stem_2 / stem_3 / stem_4 trail it as it sways; states "
                             "plain / snowy (snow on each tier).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "evergreen_tree"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"evergreen_tree-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
