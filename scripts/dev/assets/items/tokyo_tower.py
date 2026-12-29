#!/usr/bin/env python3
"""Tokyo Tower in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: splayed legs with an arch between them, the lattice shaft in orange and white
  bands) + mast (the antenna) + deck / deck_top (the big observation deck halfway up, the small one higher) + windows
  (the window strips of both decks: states off / on), the same in every style;
- ``PROPS``: proportions per style (shaft profile, arch, decks, mast, colour bands);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + window states.

    python scripts/dev/assets/items/tokyo_tower.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/tokyo_tower.py --style simple --save

Large scenery (place-building): no root motion, only the window lights change.

Styles differ by shape language: rounded = a chubby flared toy tower with pill decks and a fat mast; simple = straight
card facets, a cornered arch, block decks and one straight-chord shade; professional = the slim real curve with an
X-braced steel lattice, two-storey deck and a stepped antenna.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, even, fillet, spline, thick  # noqa: E402

META = dict(id="tokyo_tower", name="Tokyo tower", emoji="1F5FC", group="travel_places", subgroup="place-building",
            kind="place", template="object_rigid", size_cm={"h": 33300, "w": 10800}, drawn="side", main="steel",
            tier=2, tags=["tokyo", "tower", "japan", "landmark", "lattice", "observation", "antenna", "building",
                          "place"],
            aliases=["lattice tower", "radio tower", "observation tower"])

SKELETON = {"body": (None, 0), "mast": ("body", -1), "deck": ("body", 1), "deck_top": ("body", 1),
            "windows": ("body", 2)}

# profile = (y, half width) from the ground up; arch = (half width at the ground, top y); bands = white (y low, y high);
# a deck = (half width, y bottom, y top); mast = (half width at the bottom, at the tip, tip y)
PROPS = {
    "rounded": {"profile": [(0, 37), (-24, 29), (-50, 21), (-76, 15.5), (-104, 12), (-150, 9)], "arch": (19, -34),
                "bands": [(-44, -60), (-118, -134)], "deck": (25, -86, -108), "deck_top": (16, -142, -157),
                "mast": (5, 4, -200)},
    "simple": {"profile": [(0, 34), (-46, 20), (-92, 11), (-150, 7)], "arch": (19, -32),
               "bands": [(-46, -62), (-116, -132)], "deck": (21, -88, -107), "deck_top": (12.5, -144, -156),
               "mast": (4.5, 2.6, -200)},
    "professional": {"profile": [(0, 32), (-26, 22.5), (-52, 15.5), (-86, 10), (-118, 7), (-150, 5)],
                     "arch": (22, -22), "bands": [(-44, -60), (-112, -124), (-136, -150)],
                     "deck": (15.5, -88, -103), "deck_top": (8.5, -148, -156), "mast": (3.4, 2.2, -200)},
}


def joints(P):
    return {"body": (0, 0), "mast": (0, P["deck_top"][2]), "deck": (0, P["deck"][1]),
            "deck_top": (0, P["deck_top"][1]), "windows": (0, sum(P["deck"][1:]) / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def half(line, y):
    """Half width of the shaft at height y, along the polyline ``line`` of (y, half width)."""
    for (y0, w0), (y1, w1) in zip(line, line[1:]):
        if y1 <= y <= y0:
            return w0 + (w1 - w0) * (y - y0) / (y1 - y0)
    return line[-1][1]


def edge(line, lo, hi):
    """The right edge from y lo up to y hi: every corner of the profile between them kept."""
    return [[half(line, lo), lo]] + [[w, y] for y, w in line if hi < y < lo] + [[half(line, hi), hi]]


def slab(line, lo, hi, inset=0.0):
    """The shaft between two heights, closed."""
    right = [[x - inset, y] for x, y in edge(line, lo, hi)]
    return right + [[-x, y] for x, y in reversed(right)]


def cross(line, lo, hi, width, share=0.72):
    """One X brace of the lattice between two heights, as two bars."""
    a, b = half(line, lo) * share, half(line, hi) * share
    return [thick([[-a, lo], [b, hi]], width), thick([[a, lo], [-b, hi]], width)]


def windows(r, J, draw):
    part(r, J, "windows")
    draw("$window")
    r.draw("on")
    draw("$lamp")
    r.draw()


# rounded ------------------------------------------------------------------------------------------------------------

def draw_rounded(r, J, P):
    line = [(y, x) for x, y in spline([[w, y] for y, w in P["profile"]], per=6, closed=False)]
    aw, ay = P["arch"]
    top = line[-1][0]
    mw, mt, my = P["mast"]
    part(r, J, "mast")
    r.rrect(-mw, my, 2 * mw, top - my, mw, "$steel")
    r.rrect(-mw, -183, 2 * mw, 10, 0, "$white", stroke="none")
    part(r, J, "body")
    right = edge(line, 0, top)
    arch = [[aw * 0.98, 0], [aw * 0.9, ay * 0.45], [aw * 0.56, ay * 0.86], [0, ay]]
    arch = spline(arch + [[-x, y] for x, y in reversed(arch[:-1])], per=5, closed=False)
    hull = right + [[-x, y] for x, y in reversed(right)] + [list(p) for p in reversed(arch)]
    n = len(right)
    rad = [0] * len(hull)
    rad[0] = rad[2 * n - 1] = rad[2 * n] = rad[-1] = 5
    r.poly(even(fillet(hull, rad), 3), "$steel", smooth=True)
    for bar in cross(line, -62, -84, 5):
        r.poly(bar, "$brace", stroke="none")
    for lo, hi in P["bands"]:
        r.poly(slab(line, lo, hi, 0.4), "$white", stroke="none")
    for pid in ("deck", "deck_top"):
        w, lo, hi = P[pid]
        part(r, J, pid)
        r.rrect(-w, hi, 2 * w, lo - hi, (lo - hi) * 0.42, "$white")

    def draw(fill):
        r.rrect(-18, -100, 36, 7, 3.5, fill, stroke="none")
        r.rrect(-10, -152, 20, 5, 2.5, fill, stroke="none")
    windows(r, J, draw)


# simple -------------------------------------------------------------------------------------------------------------

def draw_simple(r, J, P):
    line = P["profile"]
    aw, ay = P["arch"]
    top = line[-1][0]
    mw, mt, my = P["mast"]
    part(r, J, "mast")
    r.poly([[-mw, top], [-mt, my], [mt, my], [mw, top]], "$steel")
    r.poly([[-3.8, -172], [-3.3, -183], [3.3, -183], [3.8, -172]], "$white", stroke="none")
    part(r, J, "body")
    right = edge(line, 0, top)
    arch = [[aw, 0], [aw * 0.62, ay * 0.8], [aw * 0.3, ay], [-aw * 0.3, ay], [-aw * 0.62, ay * 0.8], [-aw, 0]]
    r.poly(right + [[-x, y] for x, y in reversed(right)] + arch[::-1], "$steel")
    for bar in cross(line, -62, -87, 5.6, 0.74):
        r.poly(bar, "$brace", stroke="none")
    for lo, hi in P["bands"]:
        r.poly(slab(line, lo, hi, 0.4), "$white", stroke="none")
    # one straight chord down the right side, cut per colour band
    lit = [(0, 24), (-150, -5)]
    cuts = [0] + [y for band in P["bands"] for y in band] + [top]
    for i, (lo, hi) in enumerate(zip(cuts, cuts[1:])):
        chord = [[half(lit, hi), hi], [half(lit, lo), lo]]
        r.poly([[x - 0.4, y] for x, y in edge(line, lo, hi)] + chord, "$white.shade" if i % 2 else "$steel.shade",
               stroke="none")
    for pid in ("deck", "deck_top"):
        w, lo, hi = P[pid]
        part(r, J, pid)
        r.poly([[-w * 0.8, lo], [-w, lo - (lo - hi) * 0.4], [-w, hi], [w, hi], [w, lo - (lo - hi) * 0.4],
                [w * 0.8, lo]], "$white")
        r.poly([[w * 0.1, lo], [w, lo - (lo - hi) * 0.62], [w, lo - (lo - hi) * 0.4], [w * 0.8, lo]], "$white.shade",
               stroke="none")

    def draw(fill):
        r.rrect(-16, -103, 32, 6, 0.8, fill, stroke="none")
        r.rrect(-8.5, -153.5, 17, 5, 0.7, fill, stroke="none")
    windows(r, J, draw)


# professional -------------------------------------------------------------------------------------------------------

def bay(line, lo, hi, bar):
    """The four triangles seen through of an X-braced lattice bay (chords and braces ``bar`` wide)."""
    a, b, m = half(line, lo) - bar, half(line, hi) - bar, bar * 0.62
    y0, y1 = lo - bar * 0.5, hi + bar * 0.5
    yc = y0 + (y1 - y0) * a / (a + b)
    side = [[a, y0 - m * 1.5], [b, y1 + m * 1.5], [m * 1.3, yc]]
    return [[[-a + m * 1.6, y0], [a - m * 1.6, y0], [0, yc + m]], [[-b + m * 1.6, y1], [b - m * 1.6, y1], [0, yc - m]],
            side, [[-x, y] for x, y in side]]


def draw_professional(r, J, P):
    line = [(y, x) for x, y in spline([[w, y] for y, w in P["profile"]], per=5, closed=False)]
    aw, ay = P["arch"]
    top = line[-1][0]
    mw, mt, my = P["mast"]
    part(r, J, "mast")
    r.poly([[-mw, top], [-mw, -178], [-mt, -178], [-mt, my], [mt, my], [mt, -178], [mw, -178], [mw, top]], "$steel")
    r.rrect(-mw, -171, 2 * mw, 7, 0, "$white", stroke="none")
    r.rrect(-mt, -191, 2 * mt, 6, 0, "$white", stroke="none")
    part(r, J, "body")
    # legs up to the arch's crown
    right = edge(line, 0, -28)
    arch = spline([[aw, 0], [aw * 0.86, ay * 0.55], [aw * 0.5, ay * 0.9], [0, ay], [-aw * 0.5, ay * 0.9],
                   [-aw * 0.86, ay * 0.55], [-aw, 0]], per=4, closed=False)
    r.poly(right + [[-x, y] for x, y in reversed(right)] + [list(p) for p in reversed(arch)], "$steel")
    out = edge(line, -4, -27)
    r.poly([[x - 0.5, y] for x, y in out] + [[x - 4.5, y] for x, y in reversed(out)], "$steel.shade", stroke="none")
    out = edge(line, -8, -24)
    r.poly([[-x + 2, y] for x, y in out] + [[-x + 4.8, y] for x, y in reversed(out)], "$steel.light", stroke="none")
    cuts = [-28] + [y for band in P["bands"] for y in band]
    white = [i % 2 == 1 for i in range(len(cuts))]
    for i, (lo, hi) in enumerate(zip(cuts, cuts[1:] + [top])):
        if lo <= hi:
            continue
        r.poly(slab(line, lo, hi), "$white" if white[i] else "$steel")
        for lo2, hi2 in ([(lo, hi)] if lo - hi < 20 else [(-60, -74), (-74, -88), (-103, -112)]):
            tris = bay(line, lo2, hi2, 1.9 if lo2 > -100 else 1.4)
            if all(min(max(c) - min(c) for c in zip(*tri)) >= 2.5 for tri in tris):
                for tri in tris:
                    r.poly(tri, "$white.shade" if white[i] else "$brace", stroke="none")
    for s in (-1, 1):
        r.rrect(min(s * (aw - 2), s * 34), -4, 36 - aw, 4, 0.6, "$foot")
    for pid in ("deck", "deck_top"):
        w, lo, hi = P[pid]
        d = lo - hi
        part(r, J, pid)
        r.poly([[-w * 0.72, lo], [-w, lo - d * 0.32], [-w, hi + 1.5], [-w * 0.9, hi], [w * 0.9, hi], [w, hi + 1.5],
                [w, lo - d * 0.32], [w * 0.72, lo]], "$white")
        r.poly([[-w * 0.72, lo], [-w, lo - d * 0.32], [w, lo - d * 0.32], [w * 0.72, lo]], "$white.shade",
               stroke="none")

    def draw(fill):
        r.rrect(-13, -101, 26, 3, 0.4, fill, stroke="none")
        r.rrect(-13, -96, 26, 3, 0.4, fill, stroke="none")
        r.rrect(-6.5, -154, 13, 3, 0.4, fill, stroke="none")
    windows(r, J, draw)


COLOURS = {
    "rounded": {"steel": "#ff6a2e", "white": "#fff3dc", "brace": "#d8461a", "window": "#4a4f5a", "lamp": "#ffd23f",
                "line": "#5a2410"},
    "simple": {"steel": "#f8743a", "white": "#fff3dc", "brace": "#cf4f1e", "window": "#4a4f5a", "lamp": "#ffd23f",
               "line": "#8f3d14"},
    "professional": {"steel": "#d9643a", "white": "#f8efdc", "brace": "#96401f", "window": "#3b4048",
                     "lamp": "#e2b843", "foot": "#9b9ea3", "line": "#5c2a17"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chubby flared toy tower with pill decks and a fat mast",
        "simple": "straight card facets, a cornered arch, block decks, one straight-chord shade",
        "professional": "the slim real curve with a steel lattice, a two-storey deck, a stepped antenna, concrete feet"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Tokyo tower", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, joints(P), P)
    r.view("side", {})
    r.state("off", {"windows": {"swap": "plain"}})
    r.state("on", {"windows": {"swap": "on"}})
    r.data["description"] = (f"{style.capitalize()} Tokyo Tower: {LOOK[style]}; orange steel with white bands on "
                             "splayed legs with an arch, a big white observation deck halfway up, a small one higher "
                             "and an antenna on top (states off / on light the deck windows); large scenery, no root "
                             "motion.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "tokyo_tower"),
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
        sheet.save(os.path.join(a.out, f"tokyo_tower-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
