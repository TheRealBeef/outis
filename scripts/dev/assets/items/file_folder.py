#!/usr/bin/env python3
"""File folder in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: back cover with the tab, the sheets inside, the spine) + lid (std lid: the front
  cover, its joint on the spine hinge at the bottom) + hinge_side / cover_side (the front cover as the side view
  shows it, on the side-view hinge), the same in every style;
- ``PROPS``: proportions per style (width, back / front cover height, tab, three-quarter offset, corner radius);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open) + colour variant blue.

    python scripts/dev/assets/items/file_folder.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/file_folder.py --style simple --save

Drawn three-quarter: the folder stands on its spine, turned a little right (the back cover with its tab sits up-left
of the front cover). open: the front cover tips forward towards the viewer about the spine (three-quarter: scale_y
about the hinge; side: hinge_side turns), showing the sheets inside.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="file_folder", name="file folder", emoji="1F4C1", group="objects", subgroup="office",
            tags=["folder", "file", "document", "office", "papers", "archive"], kind="object",
            template="object_hinged", size_cm=27, drawn="three_quarter", main="card", tier=1,
            aliases=["folder", "open file folder", "file"])

SKELETON = {"body": (None, 0), "lid": ("body", 2), "hinge_side": ("body", 2), "cover_side": ("hinge_side", 2)}
OPEN_SCALE = 0.42
OPEN_SIDE = 52

PROPS = {
    "rounded": {"W": 172, "H": 126, "Hf": 112, "k": 11, "dy": 7, "t0": 0.12, "t1": 0.48, "th": 20, "rr": 17,
                "D": 30, "ct": 9},
    "simple": {"W": 178, "H": 128, "Hf": 114, "k": 10, "dy": 6, "t0": 0.05, "t1": 0.38, "th": 16, "rr": 4,
               "D": 24, "ct": 7},
    "professional": {"W": 186, "H": 132, "Hf": 120, "k": 7, "dy": 4, "t0": 0.05, "t1": 0.36, "th": 13, "rr": 2.5,
                     "D": 16, "ct": 4},
}


class Geo:
    """Three-quarter layout shared by every style."""

    def __init__(self, P):
        self.P = P
        self.x0 = -P["W"] / 2 + P["k"] / 2
        self.x1 = self.x0 + P["W"]
        self.bx0, self.bx1 = self.x0 - P["k"], self.x1 - P["k"]
        self.by0, self.by1 = -P["dy"], -P["dy"] - P["H"]
        self.top = self.by1 - P["th"]

    def hull(self):
        """Back cover with its tab, plus the open left side down to the spine: one outline round it."""
        P = self.P
        xa, xb = self.bx0 + P["t0"] * P["W"], self.bx0 + P["t1"] * P["W"]
        s = P["th"] * 0.75
        return [(self.x0, 0), (self.bx0, self.by0), (self.bx0, self.by1), (xa, self.by1), (xa + s, self.top),
                (xb - s, self.top), (xb, self.by1), (self.bx1, self.by1), (self.bx1, 0)]

    def front(self):
        return [(self.x0, -self.P["Hf"]), (self.x1, -self.P["Hf"]), (self.x1, 0), (self.x0, 0)]

    def sheet(self, i):
        """Sheet i inside (0 back, 1 front): top-left-ish rectangle, hidden by the closed cover."""
        P = self.P
        sx0 = self.bx0 + P["W"] * (0.1 + 0.03 * i)
        sx1 = self.bx1 - P["W"] * (0.1 - 0.03 * i)
        top = self.by1 + P["H"] * (0.1 + 0.05 * i)
        return sx0 + 2 * i, top, sx1 - sx0, -P["Hf"] * 0.2 - top


def rpath(pts, rads):
    """SVG path of a polygon with a corner radius per point (quadratic curve rad px back from each corner)."""
    n, out = len(pts), []
    for i in range(n):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % n]
        rad = rads[i] if isinstance(rads, (list, tuple)) else rads

        def toward(a, b):
            d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
            k = min(rad, d / 2) / d
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        a, b = toward(p1, p0), toward(p1, p2)
        out.append(f"{'M' if not i else 'L'} {a[0]:.1f} {a[1]:.1f} Q {p1[0]:g} {p1[1]:g} {b[0]:.1f} {b[1]:.1f}")
    return " ".join(out) + " Z"


def joints(G):
    P = G.P
    return {"body": (0.0, 0.0), "lid": ((G.x0 + G.x1) / 2, 0.0),
            "hinge_side": (P["D"] / 2 - P["ct"] / 2, -P["ct"] / 2), "cover_side": (P["D"] / 2 - P["ct"] / 2,
                                                                                  -P["ct"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "lid") else None, z=z)


def empty_views(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def sheets(r, G, P, rad, line_h, stroke):
    """The sheets inside: white pages with grey text lines (stroke none details)."""
    for i in range(2):
        x, y, w, h = G.sheet(i)
        r.rrect(x, y, w, h, rad, "$paper", **({} if stroke else {"stroke": "none"}))
        if i == 1:
            for j in range(3):
                ly = y + h * 0.16 + j * line_h * 2.6
                lw = w * (0.72 if j < 2 else 0.45)
                r.rrect(x + w * 0.12, ly, lw, line_h, line_h / 2 if rad > 5 else line_h * 0.12, "$text",
                        stroke="none")


def side_body(r, P, style):
    """Side view (front to the right): back cover slab (with the tab's height), sheets, the spine at the bottom."""
    D, ct = P["D"], P["ct"]
    top = -P["dy"] - P["H"] - P["th"]
    rad = {"rounded": ct / 2, "simple": 1, "professional": 0.6}[style]
    r.draw("side")
    ptop = -P["dy"] - P["H"] * 0.9
    px1 = D / 2 - ct + 1
    r.path(rpath([(-D / 2, top), (-D / 2 + ct, top), (-D / 2 + ct, ptop), (px1, ptop), (px1, -ct), (D / 2, -ct),
                  (D / 2, 0), (-D / 2, 0)], [rad, rad, 0, 0, 0, 0, rad if style == "rounded" else 1, rad * (1.6 if style == "rounded" else 1)]),
           "$card.shade")
    r.rrect(-D / 2 + ct - 0.5, ptop + 0.5, px1 - (-D / 2 + ct) - 0.5, -ct - ptop, 0, "$paper",
            **({} if style == "professional" else {"stroke": "none"}))
    r.draw()


def side_cover(r, P, style):
    D, ct = P["D"], P["ct"]
    rad = {"rounded": ct / 2, "simple": 1, "professional": 0.6}[style]
    r.draw("side")
    r.rrect(D / 2 - ct, -P["Hf"], ct, P["Hf"], rad, "$card")
    r.draw()


def draw_rounded(r, J, P):
    G = Geo(P)
    R = P["rr"]
    part(r, J, "body")
    hull = G.hull()
    r.path(rpath(hull, [R * 0.6, R * 0.6, R, 7, 9, 9, 7, R, 0]), "$card.shade")
    sheets(r, G, P, 6, 5, stroke=False)
    side_body(r, P, "rounded")
    part(r, J, "lid")
    r.path(rpath(G.front(), [R, R, R, R]), "$card")
    empty_views(r, "side")
    part(r, J, "hinge_side")
    part(r, J, "cover_side")
    side_cover(r, P, "rounded")


def draw_simple(r, J, P):
    G = Geo(P)
    R = P["rr"]
    part(r, J, "body")
    r.path(rpath(G.hull(), [R, R, R, 2, 2, 2, 2, R, 0]), "$card.shade")
    sheets(r, G, P, 2, 4, stroke=False)
    side_body(r, P, "simple")
    part(r, J, "lid")
    face = G.front()
    r.path(rpath(face, [R, R, R, R]), "$card")
    _, dark = chord_split([(G.x0 + 2, -P["Hf"] + 2), (G.x1 - 2, -P["Hf"] + 2), (G.x1 - 2, -2), (G.x0 + 2, -2)],
                          (G.x0 + P["W"] * 0.42, -2), (G.x1 - 2, -P["Hf"] * 0.62), least=6)
    if dark:
        r.poly(dark, "$card.shade", stroke="none")
    empty_views(r, "side")
    part(r, J, "hinge_side")
    part(r, J, "cover_side")
    side_cover(r, P, "simple")


def draw_professional(r, J, P):
    G = Geo(P)
    R = P["rr"]
    part(r, J, "body")
    r.path(rpath(G.hull(), [R, R, R, 1.5, 1.5, 1.5, 1.5, R, 0]), "$card.shade")
    sheets(r, G, P, 1.5, 2.6, stroke=True)
    side_body(r, P, "professional")
    part(r, J, "lid")
    r.path(rpath(G.front(), [R, R, R, R]), "$card")
    Hf = P["Hf"]
    r.poly([(G.x0 + 2, -Hf + 2), (G.x1 - 2, -Hf + 2), (G.x1 - 2, -Hf + 6), (G.x0 + 2, -Hf + 6)], "$card.light",
           stroke="none")
    r.poly([(G.x0 + 10, -Hf + 14), (G.x0 + 64, -Hf + 14), (G.x0 + 58, -Hf + 19), (G.x0 + 10, -Hf + 19)],
           "$card.light", stroke="none")
    y = -12
    r.poly([(G.x0 + 3, y - 1.3), (G.x1 - 3, y - 1.3), (G.x1 - 3, y + 1.3), (G.x0 + 3, y + 1.3)], "$card.shade",
           stroke="none")
    empty_views(r, "side")
    part(r, J, "hinge_side")
    part(r, J, "cover_side")
    side_cover(r, P, "professional")


COLOURS = {
    "rounded": {"card": "#f0b040", "paper": "#fffdf6", "text": "#9aa3ad", "line": "#5a3a10"},
    "simple": {"card": "#f5c04a", "paper": "#fffdf6", "text": "#9aa3ad", "line": "#8a6414"},
    "professional": {"card": "#d9ad5b", "paper": "#f8f6ef", "text": "#9b9ea3", "line": "#5a4520"},
}
VARIANTS = {
    "rounded": {"blue": {"card": "#3d8bff", "line": "#143468"}},
    "simple": {"blue": {"card": "#3d8bff", "line": "#1f4f99"}},
    "professional": {"blue": {"card": "#3a7cc4", "line": "#1f3f66"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft-cornered toy folder", "simple": "crisp cut-card folder with a chord shade",
        "professional": "clean manila folder with a lit edge and score creases"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("File folder", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "lid": {"swap": "side"}, "cover_side": {"swap": "side"}})
    r.state("closed", {"lid": {"swap": "plain", "scale_y": 1}, "hinge_side": {"rotate": 0}})
    r.state("open", {"lid": {"swap": "plain", "scale_y": OPEN_SCALE}, "hinge_side": {"rotate": 0}})
    r.state("closed@side", {"lid": {"swap": "side", "scale_y": 1}, "hinge_side": {"rotate": 0}})
    r.state("open@side", {"lid": {"swap": "side", "scale_y": 1}, "hinge_side": {"rotate": OPEN_SIDE}})
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]}, three-quarter view standing on its spine, tab on "
                             "the back cover; side view; states closed, open (the front cover tips forward, the "
                             "sheets show); colour variant blue (manila default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch2",
                                                  "file_folder"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"file_folder-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
