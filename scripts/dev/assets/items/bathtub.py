#!/usr/bin/env python3
"""Bathtub in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the tub hull with its rolled rim) + feet (the claw feet, behind the hull) + tap
  (the chrome gooseneck tap on the left end) + stream (tap water, drawn only in the filling state) + water (the foam
  heaped over the rim; drawings low / none) + seat (drawing-less spot on the tub floor: attach a bather), the same
  in every style;
- ``PROPS``: proportions per style (rim width, rim height, rim sag, bottom width, feet height, foam height);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states full / filling / empty.

    python scripts/dev/assets/items/bathtub.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bathtub.py --style simple --save

Drawn side (the catalogue view: the tub's long face): a white clawfoot tub on four (two seen) chrome claw feet, a
gooseneck tap on the left end and white foam heaped over the rim. Rounded = one soft rounded hull, pill feet, round
bubbles, flat toy colours; simple = cut-card hull with straight flared sides and small corners, faceted bubbles and
one straight-chord shade; professional = a real-ratio roll-top tub with ball-and-claw feet, hard underside shade,
inner colour edges and a white gloss streak.
Rig coords: y down, ground at y 0, x 0 under the middle of the whole drawing; light from the top left.
Furniture: no default motion (household fixture); states change the water only.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, thick  # noqa: E402

META = dict(id="bathtub", name="bathtub", emoji="1F6C1", group="objects", subgroup="household",
            tags=["bathtub", "bath", "tub", "bubble bath", "bathroom", "furniture", "household", "home"],
            kind="object", template="object_rigid", drawn="side", main="enamel", tier=1,
            aliases=["bathtub", "bath", "tub", "bubble bath"])

REAL_W = 170.0

SKELETON = {"feet": ("body", -1), "body": (None, 0), "water": ("body", -2), "stream": ("tap", -3),
            "tap": ("body", 1), "seat": ("body", 2)}
ORDER = ("body", "feet", "water", "tap", "stream", "seat")

PROPS = {
    "rounded": {"hw": 96, "RIM": 78, "SAG": 6, "bw": 74, "FH": 16, "BUL": 6, "foot": 60, "FW": 18, "FOAM": 26,
                "lip": 8, "tw": 7, "TH": 34},
    "simple": {"hw": 98, "RIM": 76, "SAG": 0, "bw": 78, "FH": 15, "BUL": 0, "foot": 62, "FW": 16, "FOAM": 24,
               "lip": 7, "tw": 6, "TH": 32},
    "professional": {"hw": 100, "RIM": 72, "SAG": 7, "bw": 72, "FH": 14, "BUL": 5, "foot": 64, "FW": 15,
                     "FOAM": 22, "lip": 6, "tw": 4.5, "TH": 28},
}


class Geo:
    """The tub shared by every style: rim line, flared ends, curved bottom; tap on the left end."""

    def __init__(self, P):
        self.P = P
        self.hw, self.bw = P["hw"], P["bw"]

    def top(self, x):
        """Rim y at x (ends highest, a little sag in the middle)."""
        u = max(-1.0, min(1.0, x / self.hw))
        return -self.P["RIM"] + self.P["SAG"] * (1 - u * u)

    def bot(self, x):
        """Hull bottom y at x (lowest in the middle)."""
        u = max(-1.0, min(1.0, x / self.bw))
        return -self.P["FH"] - self.P["BUL"] * u * u

    def hull(self, n=14, end=10):
        """The hull outline, clockwise from the top left: rim, right end curve, bottom, left end curve."""
        hw, bw = self.hw, self.bw
        top = [[hw * (-1 + 2 * i / n), self.top(hw * (-1 + 2 * i / n))] for i in range(n + 1)]
        right = _quad((hw, self.top(hw)), (hw - 4, self.bot(bw) - 6), (bw, self.bot(bw)), end)[1:-1]
        bottom = [[bw * (1 - 2 * i / n), self.bot(bw * (1 - 2 * i / n))] for i in range(n + 1)]
        left = _quad((-bw, self.bot(bw)), (-hw + 4, self.bot(bw) - 6), (-hw, self.top(-hw)), end)[1:-1]
        return top + right + bottom + left

    @property
    def tap_x(self):
        return -self.hw + 16


def _quad(a, c, b, n):
    return [[(1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0],
             (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]] for t in (i / n for i in range(n + 1))]


def joints(G):
    P = G.P
    tx = G.tap_x
    return {"body": (0.0, 0.0), "feet": (0.0, round(-P["FH"], 1)), "water": (0.0, round(G.top(0), 1)),
            "tap": (round(tx, 1), round(G.top(tx), 1)), "stream": (round(tx + 18, 1), round(G.top(tx) - P["TH"] + 8, 1)),
            "seat": (0.0, round(-P["FH"] - 8, 1))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def tap_line(G):
    """The gooseneck's centre line: up from the rim, over and down to the spout."""
    P = G.P
    tx, ty = G.tap_x, G.top(G.tap_x)
    h = P["TH"]
    pts = [[tx, ty + 2], [tx, ty - h + 10]]
    for i in range(1, 8):
        a = math.pi - math.pi * i / 7
        pts.append([tx + 9 + 9 * math.cos(a), ty - h + 10 - 9 * math.sin(a)])
    pts.append([tx + 18, ty - h + 14])
    return pts


def stream_pts(G, w):
    """The tap stream: a slim tapered column from the spout down into the tub (below the rim, behind the wall)."""
    P = G.P
    x = G.tap_x + 18
    y0 = G.top(G.tap_x) - P["TH"] + 13
    y1 = G.top(x) + 10
    return [[x - w / 2, y0], [x + w / 2, y0], [x + w / 2 + 1, y1], [x - w / 2 - 1, y1]]


def bubbles(G, low=False):
    """Foam bubbles (cx, cy, r) heaped over the rim, biggest in the middle."""
    P = G.P
    F = P["FOAM"] * (0.35 if low else 1.0)
    out = []
    xs = [-58, -36, -14, 8, 30, 52, 72]
    rs = [0.48, 0.62, 0.78, 0.82, 0.7, 0.56, 0.4]
    for x, k in zip(xs, rs):
        rad = max(6.0, F * k * 0.62 + (3 if not low else 6))
        out.append((x, G.top(x) - F * k + rad * 0.55, rad))
    if not low:
        for x, k in ((-25, 0.95), (19, 1.0), (52, 0.62)):
            rad = F * 0.36
            out.append((x, G.top(x) - F * k - rad * 0.1, rad))
    return out


def foam_core(G, low):
    """A stroke-none core under the bubbles (no specks of page between them)."""
    F = G.P["FOAM"] * (0.35 if low else 1.0)
    xs = range(-58, 73, 6)
    return [[x, G.top(x) + 3] for x in xs] + [[x, G.top(x) - F * 0.45] for x in reversed(xs)]


def draw_rounded(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    hull = G.hull()
    r.poly(even(fillet(hull, 6), 3), "$enamel", smooth=True)
    lip = [[x, G.top(x) + P["lip"]] for x in range(-G.hw + 8, G.hw - 7, 8)]
    r.poly(thick(lip, 3.5), "$enamel.shade", stroke="none")
    band = [[x, G.bot(x) - 2] for x in range(-20, int(G.bw) + 1, 6)]
    band += [[G.bw + 8, G.bot(G.bw) - 14]]
    band += [[x, G.bot(x) - 2 - 9 * min(1.0, (x + 20) / 50)] for x in range(int(G.bw), -21, -6)]
    r.poly(even(soft(band, 4), 3), "$enamel.shade", smooth=True, stroke="none")
    part(r, J, "feet")
    for fx in (-P["foot"], P["foot"]):
        r.capsule([fx, -P["FH"] - 4], [fx + (4 if fx > 0 else -4), -P["FW"] * 0.35], P["FW"] * 0.33, fill="$chrome")
        r.ellipse(fx + (5 if fx > 0 else -5), -P["FW"] * 0.24, P["FW"] * 0.5, P["FW"] * 0.24, "$chrome")
    part(r, J, "water")
    _round_foam(r, G, False)
    r.draw("low")
    _round_foam(r, G, True)
    r.draw("none")
    r.draw()
    part(r, J, "tap")
    r.poly(even(thick(tap_line(G), P["tw"]), 2), "$chrome", smooth=True)
    tx, ty = G.tap_x, G.top(G.tap_x)
    r.ellipse(tx, ty - 1, 8, 4.5, "$chrome")
    part(r, J, "stream")
    r.draw("on")
    r.poly(stream_pts(G, 6), "$water", stroke="none")
    r.draw()
    part(r, J, "seat")


def _round_foam(r, G, low):
    bs = bubbles(G, low)
    r.poly(foam_core(G, low), "$foam", stroke="none")
    for cx, cy, rad in bs:
        r.circle(cx, cy, rad, "$foam")


def facet(cx, cy, rad, n=8, rot=22.5):
    return [[cx + rad * math.cos(math.radians(rot + 360 * i / n)), cy + rad * math.sin(math.radians(rot + 360 * i / n))]
            for i in range(n)]


def draw_simple(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    hw, bw, rim, fh = G.hw, G.bw, -P["RIM"], -P["FH"]
    hull = [[-hw - 2, rim], [hw + 2, rim], [hw + 2, rim + P["lip"]], [hw - 2, rim + P["lip"] + 2],
            [bw, fh - 4], [bw - 6, fh], [-bw + 6, fh], [-bw, fh - 4], [-hw + 2, rim + P["lip"] + 2],
            [-hw - 2, rim + P["lip"]]]
    r.poly(fillet(hull, [3, 3, 1, 0, 2, 2, 2, 2, 0, 1]), "$enamel")
    _lit, dark = shade_split(hull, (bw - 70, fh + 1), (hw + 4, rim + 18), least=6)
    if dark:
        r.poly(dark, "$enamel.shade", stroke="none")
    r.poly([[-hw + 1, rim + P["lip"] - 1], [hw - 1, rim + P["lip"] - 1], [hw - 3, rim + P["lip"] + 4.5],
            [-hw + 3, rim + P["lip"] + 4.5]], "$enamel.shade", stroke="none")
    part(r, J, "feet")
    for fx in (-P["foot"], P["foot"]):
        s = 1 if fx > 0 else -1
        r.poly([[fx - 5, fh - 4], [fx + 5, fh - 4], [fx + 4 + 4 * s, 0], [fx - 4 + 4 * s, 0]], "$chrome")
    part(r, J, "water")
    _simple_foam(r, G, False)
    r.draw("low")
    _simple_foam(r, G, True)
    r.draw("none")
    r.draw()
    part(r, J, "tap")
    r.poly(thick(_square_tap(G), P["tw"], join="mitre", cap="butt"), "$chrome")
    tx = G.tap_x
    r.poly([[tx - 7, rim + 1], [tx + 7, rim + 1], [tx + 5, rim - 4], [tx - 5, rim - 4]], "$chrome")
    part(r, J, "stream")
    r.draw("on")
    r.poly(stream_pts(G, 5), "$water", stroke="none")
    r.draw()
    part(r, J, "seat")


def _square_tap(G):
    P = G.P
    tx, ty = G.tap_x, G.top(G.tap_x)
    h = P["TH"]
    return [[tx, ty - 2], [tx, ty - h + 4], [tx + 18, ty - h + 4], [tx + 18, ty - h + 13]]


def _simple_foam(r, G, low):
    for cx, cy, rad in bubbles(G, low):
        pts = facet(cx, cy, rad)
        r.poly(pts, "$foam")
        _l, dark = shade_split(pts, (cx - rad, cy + rad * 0.5), (cx + rad, cy - rad * 0.2), least=3)
        if dark and rad > 9:
            r.poly(dark, "$foam.shade", stroke="none")


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    hull = G.hull(n=20, end=12)
    r.poly(fillet(hull, 3), "$enamel")
    lip = P["lip"]
    r.poly([[x, G.top(x) + lip] for x in range(-G.hw + 4, G.hw - 3, 6)] +
           [[x, G.top(x) + lip + 2.5] for x in range(G.hw - 4, -G.hw + 3, -6)], "$enamel.shade", stroke="none")
    sh = [[x, G.bot(x) - 1.5] for x in range(-int(G.bw) + 4, int(G.bw) + 1, 6)]
    sh += [[G.bw + 10, G.bot(G.bw) - 14], [G.hw - 6, G.top(G.hw) + lip + 10]]
    sh += [[x, G.bot(x) - 9 - 8 * max(0.0, x / G.bw)] for x in range(int(G.bw) - 6, -int(G.bw) + 3, -6)]
    r.poly(sh, "$enamel.shade", stroke="none")
    gx = -G.hw + 22
    r.poly(soft([[gx, G.top(gx) + lip + 6], [gx + 40, G.top(gx + 40) + lip + 5], [gx + 40, G.top(gx + 40) + lip + 8],
                 [gx + 2, G.top(gx) + lip + 10]], 1.5), "#ffffff", smooth=True, stroke="none")
    part(r, J, "feet")
    for fx in (-P["foot"], P["foot"]):
        s = 1 if fx > 0 else -1
        leg = [[fx - 5, -P["FH"] - 3], [fx + 5, -P["FH"] - 3], [fx + 3 + 3 * s, -7], [fx + 9 * s, -3],
               [fx + 10 * s, 0], [fx - 8 * s, 0], [fx - 7 * s, -3], [fx - 3 + 2 * s, -7]]
        if s < 0:
            leg = [[2 * fx - x, y] for x, y in leg]
        r.poly(fillet(leg, [1, 1, 2, 2, 1, 1, 2, 2]), "$chrome")
        fs = [[fx + 1, -P["FH"] - 2], [fx + 4, -P["FH"] - 2], [fx + 2.5 + 2 * s, -8], [fx + 2 * s, -8]]
        if s < 0:
            fs = [[2 * fx - x, y] for x, y in fs]
        r.poly(fs, "$chrome.shade", stroke="none")
    part(r, J, "water")
    _pro_foam(r, G, False)
    r.draw("low")
    _pro_foam(r, G, True)
    r.draw("none")
    r.draw()
    part(r, J, "tap")
    r.poly(thick(tap_line(G), P["tw"]), "$chrome")
    tx, ty = G.tap_x, G.top(G.tap_x)
    r.poly(fillet([[tx - 6, ty + 1], [tx + 6, ty + 1], [tx + 4, ty - 4], [tx - 4, ty - 4]], 1.2), "$chrome")
    r.poly([[tx - 1.6, ty - 5], [tx + 1.0, ty - 5], [tx + 1.0, ty - P["TH"] + 11], [tx - 1.6, ty - P["TH"] + 11]],
           "#ffffff", stroke="none")
    part(r, J, "stream")
    r.draw("on")
    r.poly(stream_pts(G, 3.5), "$water", stroke="none")
    r.draw()
    part(r, J, "seat")


def _pro_foam(r, G, low):
    bs = bubbles(G, low)
    for cx, cy, rad in bs:
        r.circle(cx, cy, rad, "$foam")
    for cx, cy, rad in bs:
        if rad > 8:
            r.poly(soft([[cx + rad * 0.1, cy + rad * 0.85], [cx + rad * 0.8, cy + rad * 0.4],
                         [cx + rad * 0.55, cy + rad * 0.2], [cx - rad * 0.05, cy + rad * 0.62]], 1.5),
                   "$foam.shade", smooth=True, stroke="none")


COLOURS = {
    "rounded": {"enamel": "#ffffff", "chrome": "#b8c4d2", "foam": "#ffffff", "water": "#7cc0ff", "line": "#2c3a50"},
    "simple": {"enamel": "#f4f6f8", "chrome": "#b8c4d2", "foam": "#ffffff", "water": "#7cc0ff", "line": "#45546a"},
    "professional": {"enamel": "#f2f4f7", "chrome": "#c4cad1", "foam": "#ffffff", "water": "#7fb6e6",
                     "line": "#4a5566"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft rounded hull on pill feet, round foam bubbles, flat colours",
        "simple": "a cut-card hull with straight flared sides, faceted bubbles and one straight-chord shade",
        "professional": "a real-ratio roll-top tub on ball-and-claw feet, hard underside shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Bathtub", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_W / (2 * G.hw)
    r.asset(style=style, **META, size_cm={"h": round((y1 - y0) * k), "w": round((x1 - x0) * k), "d": 75})
    r.state("full", {"water": {"swap": "plain"}, "stream": {"swap": "plain"}})
    r.state("filling", {"water": {"swap": "low"}, "stream": {"swap": "on"}})
    r.state("empty", {"water": {"swap": "none"}, "stream": {"swap": "plain"}})
    r.data["description"] = (f"{style.capitalize()} bathtub, side of a white clawfoot tub with a chrome tap on the "
                             f"left end and foam heaped over the rim: {LOOK[style]}; furniture (stands still); "
                             f"states full (foam) / filling (the tap runs, low foam) / empty; part seat = the tub "
                             f"floor, where a bather sits (attach).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "bathtub"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bathtub-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
