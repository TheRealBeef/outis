#!/usr/bin/env python3
""""ladder" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the whole wooden frame, rails + rungs, pivot at the middle of its feet on the floor)
  + step (drawing-less spot on the top of a middle rung: attach {"to": <ladder>, "part": "step"} stands someone
  on it, and they tilt with the ladder); the same in every style;
- ``PROPS``: per style the height, foot / top width, rail and rung thickness, rung count, rail ends;
- ``draw_<style>(r, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + states (upright / leaning against a wall).

    python scripts/dev/assets/items/ladder.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/ladder.py --style simple --save

Face-on (side = its long face) wooden ladder standing upright: two rails narrowing a little to the top, the rails
running past the top rung and below the bottom rung, rubber feet. Rounded = one soft chunky frame hull, few fat
rungs, big round rail ends, a flat shade band down the right rail; simple = a cut-card frame with straight sides
and small corners, one straight-chord shade strip on each rail and under each rung; professional = slim real-ratio
rails and more rungs, shade on the right of the rails and under the rungs, a gloss streak on the left rail, dark
rubber feet (thin colour edges from the renderer). Upright at rest (scenes lean it with the "leaning" state, or
stand it against a wall), the long thin lean of hand tools does not suit a free-standing ladder.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, fillet, in_px  # noqa: E402

META = dict(id="ladder", name="ladder", emoji="1FA9C", group="objects", subgroup="tool",
            tags=["ladder", "climb", "climbing", "step", "rungs", "tool", "diy", "reach", "up", "construction"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["wooden ladder", "rung ladder"])

SKELETON = {"body": (None, 0), "step": ("body", 1)}

LEAN = 14.0

PROPS = {
    "rounded": {"H": 176, "Wb": 66, "Wt": 56, "rail": 14, "rung": 11, "n": 5, "bot": 26, "top": 16, "step": 2,
                "foot": 8, "fw": 2.5},
    "simple": {"H": 184, "Wb": 62, "Wt": 52, "rail": 11, "rung": 10, "n": 6, "bot": 24, "top": 14, "step": 2,
               "foot": 8, "fw": 2},
    "professional": {"H": 192, "Wb": 54, "Wt": 44, "rail": 7, "rung": 6, "n": 7, "bot": 22, "top": 12,
                     "step": 3, "foot": 7, "fw": 1.5},
}

COLOURS = {
    "rounded": {"wood": "#d89a52", "rubber": "#5d6470", "line": "#5a3414"},
    "simple": {"wood": "#c98a4b", "rubber": "#5d6470", "line": "#7a4f22"},
    "professional": {"wood": "#bd8650", "rubber": "#555a63", "line": "#4c3520"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
REAL_H = 200.0


class Geo:
    """The frame's measures: rail edges at any height, rung centres."""

    def __init__(self, P):
        self.P = P
        H, n = P["H"], P["n"]
        span = H - P["bot"] - P["top"]
        self.rungs = [-(P["bot"] + span * i / (n - 1)) for i in range(n)]

    def half(self, y):
        """Outer half width at height y (y <= 0)."""
        P = self.P
        t = -y / P["H"]
        return (P["Wb"] + (P["Wt"] - P["Wb"]) * t) / 2

    def outer(self, y, side):
        return side * self.half(y)

    def inner(self, y, side):
        return side * (self.half(y) - self.P["rail"])

    def rail(self, side, y0=0.0, y1=None):
        y1 = -self.P["H"] if y1 is None else y1
        a, b = sorted((self.outer(y0, side), self.inner(y0, side)))
        c, d = sorted((self.outer(y1, side), self.inner(y1, side)))
        return [(a, y0), (c, y1), (d, y1), (b, y0)]

    def outline(self):
        """The frame's outer outline (rails + rungs as one ring): the bottom gap between the legs and the top gap
        above the top rung are open; the holes between rungs come from ``holes``."""
        P, R = self.P, self.rungs
        g = P["rung"] / 2
        H = P["H"]
        low, top = R[0], R[-1]
        pts = [(self.outer(0, -1), 0), (self.inner(0, -1), 0), (self.inner(low + g, -1), low + g),
               (self.inner(low + g, 1), low + g), (self.inner(0, 1), 0), (self.outer(0, 1), 0),
               (self.outer(-H, 1), -H), (self.inner(-H, 1), -H), (self.inner(top - g, 1), top - g),
               (self.inner(top - g, -1), top - g), (self.inner(-H, -1), -H), (self.outer(-H, -1), -H)]
        return pts

    def holes(self):
        g = self.P["rung"] / 2
        out = []
        for lo, hi in zip(self.rungs, self.rungs[1:]):
            y0, y1 = lo - g, hi + g
            out.append([(self.inner(y0, -1), y0), (self.inner(y0, 1), y0), (self.inner(y1, 1), y1),
                        (self.inner(y1, -1), y1)])
        return out

    def rung_box(self, i, extra=0.0):
        """Rung i between the rails' inner edges (``extra`` px into the rails each side)."""
        g = self.P["rung"] / 2
        y = self.rungs[i]
        return [(self.inner(y + g, -1) - extra, y + g), (self.inner(y + g, 1) + extra, y + g),
                (self.inner(y - g, 1) + extra, y - g), (self.inner(y - g, -1) - extra, y - g)]


def outline_radii(P, end, inner):
    """Corner radii for Geo.outline: ``end`` on the rail ends (feet + tops), ``inner`` where a rung meets a rail."""
    return [end, end, inner, inner, end, end, end, end, inner, inner, end, end]


def hole_pts(hole, rad):
    return fillet(hole, rad, 5) if rad else hole


def skeleton(r, G):
    r.part("body", [0, 0], parent=None, std="body", z=0)


def step_part(r, G):
    P = G.P
    y = G.rungs[P["step"]] - P["rung"] / 2
    r.part("step", [0, round(y, 2)], parent="body", z=1)


def feet(r, G, rad, stroke=True):
    P = G.P
    for side in (-1, 1):
        a, b = sorted((G.outer(0, side), G.inner(0, side)))
        w = b - a + 2 * P["fw"]
        kw = {} if stroke else {"stroke": "none"}
        r.rect(a - P["fw"], -P["foot"], w, P["foot"], "$rubber", r=rad, **kw)


def draw_rounded(r, G):
    P = G.P
    skeleton(r, G)
    r.poly(fillet(G.outline(), outline_radii(P, P["rail"] * 0.48, 4), 6), "$wood",
           holes=[hole_pts(h, 5) for h in G.holes()])
    y0, y1 = -P["foot"] - 2, -P["H"] + 8
    xo0, xo1 = G.outer(y0, 1) - 2.5, G.outer(y1, 1) - 2.5
    r.poly(fillet([(xo0 - 5.5, y0), (xo1 - 5.5, y1), (xo1, y1), (xo0, y0)], 2, 3), "$wood.shade", stroke="none")
    feet(r, G, 3.5)
    step_part(r, G)


def draw_simple(r, G):
    P = G.P
    skeleton(r, G)
    r.poly(fillet(G.outline(), outline_radii(P, 1.6, 1.2), 3), "$wood",
           holes=[hole_pts(h, 1.5) for h in G.holes()])
    for side in (-1, 1):
        y0, y1 = -P["foot"] - 1, -P["H"] + 2.5
        xo0, xo1 = G.outer(y0, side), G.outer(y1, side)
        xi0, xi1 = G.inner(y0, side), G.inner(y1, side)
        if side > 0:
            m0, m1 = xi0 + (xo0 - xi0) * 0.45, xi1 + (xo1 - xi1) * 0.45
            r.poly([(m0, y0), (m1, y1), (xo1 - 1.5, y1), (xo0 - 1.5, y0)], "$wood.shade", stroke="none")
        else:
            m0, m1 = xo0 + (xi0 - xo0) * 0.5, xo1 + (xi1 - xo1) * 0.5
            r.poly([(m0, y0), (m1, y1), (xi1, y1), (xi0, y0)], "$wood.shade", stroke="none")
    for i in range(P["n"]):
        g = P["rung"] / 2
        y = G.rungs[i]
        r.poly([(G.inner(y, -1), y - 0.2), (G.inner(y, 1), y - 0.2), (G.inner(y, 1), y + g - 0.2),
                (G.inner(y, -1), y + g - 0.2)], "$wood.shade", stroke="none")
    feet(r, G, 1.0)
    step_part(r, G)


def draw_professional(r, G):
    P = G.P
    skeleton(r, G)
    r.poly(fillet(G.outline(), outline_radii(P, 1.8, 1.0), 3), "$wood",
           holes=[hole_pts(h, 1.0) for h in G.holes()])
    y0, y1 = -P["foot"] - 0.8, -P["H"] + 1.5
    for side in (-1, 1):
        xo0, xo1 = G.outer(y0, side), G.outer(y1, side)
        xi0, xi1 = G.inner(y0, side), G.inner(y1, side)
        if side > 0:
            m0, m1 = xi0 + (xo0 - xi0) * 0.58, xi1 + (xo1 - xi1) * 0.58
            r.poly([(m0, y0), (m1, y1), (xo1 - 0.8, y1), (xo0 - 0.8, y0)], "$wood.shade", stroke="none")
        else:
            m0, m1 = xo0 + (xi0 - xo0) * 0.62, xo1 + (xi1 - xo1) * 0.62
            r.poly([(m0, y0), (m1, y1), (xi1 - 0.4, y1), (xi0 - 0.4, y0)], "$wood.shade", stroke="none")
    for i in range(P["n"]):
        g = P["rung"] / 2
        y = G.rungs[i]
        r.poly([(G.inner(y, -1), y - 0.1), (G.inner(y, 1), y - 0.1), (G.inner(y, 1), y + g - 0.5),
                (G.inner(y, -1), y + g - 0.5)], "$wood.shade", stroke="none")
    ys0, ys1 = -P["H"] * 0.3, -P["H"] + 10
    a0, a1 = G.outer(ys0, -1) + 1.4, G.outer(ys1, -1) + 1.4
    r.poly([(a0, ys0), (a1, ys1), (a1 + 2.6, ys1 + 1), (a0 + 2.6, ys0)], "$wood.light", stroke="none")
    feet(r, G, 1.0)
    step_part(r, G)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "one soft chunky frame with fat rungs and round rail ends, a shade band down the right rail",
        "simple": "cut-card frame with straight rails and small corners, one chord shade strip on the rails and "
                  "under each rung",
        "professional": "slim real-ratio rails and seven rungs, shade on the right and under the rungs, a light "
                        "streak on the left rail, thin colour edges"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    r = Rig("Ladder", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, G)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    h = REAL_H
    r.asset(style=style, size_cm={"h": h, "w": round(h * (x1 - x0) / (y1 - y0), 1), "d": 8}, **META)
    lift = round((x1 - x0) / 2 * math.sin(math.radians(LEAN)), 2)
    r.state("upright", {"body": {"rotate": 0, "y": 0}})
    r.state("leaning", {"body": {"rotate": LEAN, "y": in_px(-lift)}})
    r.data["description"] = (f"{style.capitalize()} wooden rung ladder standing upright, face-on: {LOOK[style]}; "
                             f"light-brown wood, dark grey rubber feet. States upright (rest) and leaning (top "
                             f"{LEAN:.0f} degrees to the right, against a wall). A spot part step on a middle "
                             f"rung: attach {{\"to\": <ladder>, \"part\": \"step\"}} stands a person on it (they "
                             f"tilt with the ladder). Wobbles on its feet (sway).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "ladder"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ladder-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
