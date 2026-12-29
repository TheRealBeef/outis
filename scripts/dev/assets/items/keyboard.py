#!/usr/bin/env python3
""""keyboard" (a computer keyboard) in every style (rounded, simple, professional) from one shared structure
(the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one piece: nothing moves);
- ``PROPS``: per style the slab (width, depth on screen, thickness, back-edge shift) and the key rows;
- ``draw_<style>(r, G, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/keyboard.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/keyboard.py --style simple --save

Drawn "side" as the catalogue asks, seen from the front and a little above (a flat keyboard seen edge-on is a
line): the front edge faces the viewer, the top with its key rows recedes up, the back edge a little narrower. Rounded = one chunky soft hull with fat soft keys; simple = cut-card slab with crisp keys and one
straight-chord shade; professional = thin real-ratio slab, dark case with light keycaps, a gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="keyboard", name="keyboard", emoji="2328 FE0F", group="objects", subgroup="computer",
            tags=["keyboard", "computer", "typing", "office", "desk", "keys"], kind="object",
            template="object_rigid", drawn="side", main="case", tier=1,
            aliases=["computer keyboard", "typing"])
REAL_W, REAL_D = 44.0, 15.0

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"W": 250, "k": 0.1, "dy": 82, "T": 22, "rr": 12, "g": 0.2, "band": (0.12, 0.84),
                "rows": [[1.5, 4.5, 1.5], [1] * 6, [1] * 6, [1] * 6]},
    "simple": {"W": 262, "k": 0.08, "dy": 84, "T": 17, "rr": 3, "g": 0.18, "band": (0.1, 0.86),
               "rows": [[1.3, 1.3, 5, 1.3, 1.3], [1.8] + [1] * 6 + [1.8], [1.4] + [1] * 7 + [1.4], [1] * 9]},
    "professional": {"W": 284, "k": 0.07, "dy": 88, "T": 11, "rr": 2, "g": 0.16, "band": (0.08, 0.9),
                     "rows": [[1.3, 1.3, 1.3, 6.2, 1.3, 1.3, 1.3], [2.3] + [1] * 9 + [2.3],
                              [1.8] + [1] * 10 + [1.8], [1.5] + [1] * 11 + [1.5], [1] * 12]},
}

COLOURS = {
    "rounded": {"case": "#9aa3ad", "keys": "#f7f8fa", "line": "#2b3038"},
    "simple": {"case": "#8a94a2", "keys": "#eef1f5", "line": "#474e59"},
    "professional": {"case": "#6a717c", "keys": "#e3e6ea", "well": "#474c55", "line": "#2c3036"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Geo:
    """The view shared by every style: top(u, v) is a point on the top face (u 0..1 left to right, v 0..1 front
    to back), ground(u, v) the point under it on y 0."""

    def __init__(self, P):
        self.P = P

    def top(self, u, v, lift=0.0):
        P = self.P
        x = (u - 0.5) * P["W"] * (1 - v * P["k"])
        return [round(x, 2), round(-P["T"] - v * P["dy"] - lift, 2)]

    def ground(self, u, v):
        x, y = self.top(u, v)
        return [x, round(y + self.P["T"], 2)]

    def quad(self, u0, u1, v0, v1, lift=0.0):
        return [self.top(u0, v0, lift), self.top(u1, v0, lift), self.top(u1, v1, lift), self.top(u0, v1, lift)]

    def hull(self):
        """The slab's outer shape (front face + top) as one outline."""
        return [self.ground(0, 0), self.ground(1, 0), self.top(1, 0), self.top(1, 1), self.top(0, 1),
                self.top(0, 0)]

    def front(self):
        return [self.top(0, 0), self.top(1, 0), self.ground(1, 0), self.ground(0, 0)]

    def keys(self, margin=0.05):
        """Each key's on the top face, front row first; row widths normalised to the field."""
        P = self.P
        rows = P["rows"]
        v0, v1 = P["band"]
        n = len(rows)
        rh = (v1 - v0) / n
        out = []
        for i, row in enumerate(rows):
            units = sum(row) + P["g"] * (len(row) - 1)
            unit = (1 - 2 * margin) / units
            u = margin
            gv = rh * 0.2
            for w in row:
                out.append((u, u + w * unit, v0 + i * rh + gv / 2, v0 + (i + 1) * rh - gv / 2))
                u += (w + P["g"]) * unit
        return out


def soft(pts, rad, n=3):
    """Each corner replaced by a short quadratic curve (fillet of about ``rad``)."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for k in range(n + 1):
            t = k / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)])
    return out


def even(pts, step):
    """Extra points along long edges, about ``step`` apart (smoothing overshoots into knobs otherwise)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * k / n, 2), round(p[1] + (q[1] - p[1]) * k / n, 2)] for k in range(n)]
    return out


def softpoly(r, pts, fill, rad, **kw):
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 2)), fill, smooth=True, **kw)


def part(r):
    parent, z = SKELETON["body"]
    return r.part("body", [0, 0], parent=parent, std="body", z=z)


def draw_rounded(r, G, P):
    part(r)
    softpoly(r, G.hull(), "$case", P["rr"])
    softpoly(r, G.front(), "$case.shade", P["rr"] - 2, stroke="none")
    for u0, u1, v0, v1 in G.keys(margin=0.07):
        softpoly(r, G.quad(u0, u1, v0, v1), "$keys", 4.5, stroke="none")


def draw_simple(r, G, P):
    part(r)
    r.poly(G.hull(), "$case")
    r.poly(G.front(), "$case.shade", stroke="none")
    a, b = G.top(0.62, 0), G.top(1, 0.62)
    _, dark = chord_split(G.quad(0, 1, 0, 1), a, b, least=6)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    for u0, u1, v0, v1 in G.keys():
        q = G.quad(u0, u1, v0, v1)
        lit, shade = chord_split(q, a, b, least=7)
        if lit:
            r.poly(lit, "$keys", stroke="none")
        if shade:
            r.poly(shade, "$keys.shade", stroke="none")


def draw_professional(r, G, P):
    part(r)
    r.poly(G.hull(), "$case")
    r.poly(G.front(), "$case.shade")
    v0, v1 = P["band"]
    r.poly(G.quad(0.03, 0.97, v0 - 0.03, v1 + 0.03), "$well", stroke="none")
    for u0, u1, k0, k1 in G.keys():
        r.poly(G.quad(u0, u1, k0, k1, lift=0.8), "$keys")
    r.poly([G.top(0.05, 0.985), G.top(0.42, 0.985), G.top(0.41, 0.94), G.top(0.06, 0.94)], "$case.light",
           stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    r = Rig("Keyboard", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, G, P)
    r.part("keys", G.top(0.5, sum(P["band"]) / 2), parent="body", z=1)
    w = P["W"]
    h = P["T"] + P["dy"]
    meta = dict(META)
    meta["size_cm"] = {"h": round(REAL_W * h / w, 1), "w": REAL_W, "d": REAL_D}
    r.asset(style=style, **meta)
    r.view("side", {})
    look = {"rounded": "chunky soft toy", "simple": "crisp cut-card", "professional": "thin real-ratio"}[style]
    r.data["description"] = (f"{style.capitalize()} computer keyboard seen from the front and a little above: "
                             f"{look} grey slab with rows of light keys and a long space bar.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "keyboard"),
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
        sheet.save(os.path.join(a.out, f"keyboard-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
