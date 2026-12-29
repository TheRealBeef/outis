#!/usr/bin/env python3
"""The Kaaba in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: stone walls + marble base) + kiswa (the cloth, main colour, with its gold band) +
  door + stone (the silver-framed corner stone), the same in every style;
- ``PROPS``: proportions per style (corner, face widths, slopes, band, door);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the kiswa states (draped / raised, as in the pilgrimage season).

    python scripts/dev/assets/items/kaaba.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/kaaba.py --style simple --save

Seen from the corner that holds the stone: a narrow lit face on the left, the wide door face on the right, both under
the black cloth. The band carries plain geometric ornament, never imitation writing.
Styles differ by shape language: rounded = one soft toy cube, a fat band, a round-topped door; simple = crisp cut-card
faces with a straight fold; professional = real ratios, cloth seams, a framed curtain over the door, panel ornament.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (the right face is in shade).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import LINE_W, run  # noqa: E402
from outis_anim import Rig, bounds, fillet, soft  # noqa: E402

META = dict(id="kaaba", name="Kaaba", emoji="1F54B", group="travel_places", subgroup="place-religious",
            tags=["kaaba", "mecca", "makkah", "islam", "muslim", "mosque", "pilgrimage", "hajj", "umrah", "religion",
                  "building"],
            kind="place", template="object_rigid", drawn="side", main="kiswa", tier=3)
REAL_H = 1310

SKELETON = {"body": (None, 0), "kiswa": ("body", 1), "door": ("body", 2), "stone": ("body", 3)}

# c = corner x, l / r = outer edges x, h = corner height, top / foot = how far the far edges come down / up,
# base = marble height, band = (v0, v1) of the wall height, door = (u0, u1, v0, v1) on the right face,
# lift = v of the raised cloth's lower edge, strip = v height of the white cloth under it
PROPS = {
    "rounded": {"c": -28, "l": -76, "r": 76, "h": 146, "top": 9, "foot": 5, "base": 13, "band": (0.66, 0.8),
                "door": (0.2, 0.52, 0.2, 0.53), "lift": 0.36, "strip": 0.11},
    "simple": {"c": -30, "l": -78, "r": 76, "h": 148, "top": 13, "foot": 6, "base": 11, "band": (0.67, 0.79),
               "door": (0.2, 0.48, 0.2, 0.52), "lift": 0.35, "strip": 0.1},
    "professional": {"c": -28, "l": -80, "r": 74, "h": 152, "top": 15, "foot": 6, "base": 8, "band": (0.68, 0.765),
                     "door": (0.2, 0.4, 0.19, 0.44), "lift": 0.31, "strip": 0.08},
}


class Walls:
    """Points on the two faces: u from the corner (0) outward (1; negative = the left face), v from the ground up."""

    def __init__(self, P):
        self.P = P

    def at(self, u, v):
        P = self.P
        k = abs(u)
        x = P["c"] + (P["r"] - P["c"]) * u if u >= 0 else P["c"] - (P["l"] - P["c"]) * u
        lo, hi = -P["foot"] * k, -P["h"] + P["top"] * k
        return (round(x, 2), round(lo + (hi - lo) * v, 2))

    def face(self, u0, u1, v0, v1):
        return [self.at(u0, v1), self.at(u1, v1), self.at(u1, v0), self.at(u0, v0)]

    def wrap(self, v0, v1, k=1.0):
        """A strip round both faces (one outline)."""
        return [self.at(-k, v1), self.at(0, v1), self.at(k, v1), self.at(k, v0), self.at(0, v0), self.at(-k, v0)]

    def diamond(self, u, v, du, dv):
        return [self.at(u, v + dv), self.at(u + du, v), self.at(u, v - dv), self.at(u - du, v)]


def joints(P):
    W = Walls(P)
    d = P["door"]
    return {"body": (0, 0), "kiswa": W.at(0, 1), "door": W.at((d[0] + d[1]) / 2, d[2]), "stone": W.at(0, 0.16)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": pid} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def marble(P, out):
    """The marble base: a low sloping skirt round the foot, ``out`` px wider than the walls."""
    b, f = P["base"], P["foot"]
    return [(P["l"] - 1, -f - b), (P["c"], -b), (P["r"] + 1, -f - b), (P["r"] + out, -f), (P["c"], 0),
            (P["l"] - out, -f)]


def draw_rounded(r, J, P):
    W = Walls(P)
    part(r, J, "body")
    r.poly(fillet(W.wrap(0.02, 0.5), 3), "$wall")
    r.poly(W.face(0, 0.997, 0.05, 0.48), "$wall.shade", stroke="none")
    r.poly(soft(marble(P, 6), [4, 2, 4, 5, 5, 5], 64), "$marble", smooth=True)
    part(r, J, "kiswa")

    def cloth(v0):
        r.poly(soft(W.wrap(v0, 1), [13, 5, 13, 0, 0, 0], 72), "$kiswa", smooth=True)
        r.poly(soft([W.at(0, 0.995), W.at(0.985, 0.985), W.at(0.985, v0 + 0.01), W.at(0, v0 + 0.01)],
                    [1, 12, 2, 0], 48), "$kiswa.shade", stroke="none", smooth=True)
        r.poly(W.wrap(*P["band"], 0.985), "$gold", stroke="none")
        mid = sum(P["band"]) / 2
        for u in (-0.5, 0.2, 0.5, 0.8):
            r.poly(soft(W.diamond(u, mid, 0.075 if u > 0 else 0.15, 0.04), 1.6, 20), "$kiswa", stroke="none",
                   smooth=True)

    cloth(0.09)
    r.draw("raised")
    r.poly(fillet(W.wrap(P["lift"] - P["strip"], P["lift"] + 0.03), 2), "$strip")
    cloth(P["lift"])
    r.draw()
    part(r, J, "door")
    u0, u1, v0, v1 = P["door"]
    r.poly(soft(W.face(u0, u1, v0, v1), [11, 11, 3, 3], 48), "$gold", stroke="none", smooth=True)
    um = (u0 + u1) / 2
    for a, b in ((u0 + 0.045, um - 0.018), (um + 0.018, u1 - 0.045)):
        r.poly(soft(W.face(a, b, v0 + 0.04, v1 - 0.06), 3, 32), "$gold.shade", stroke="none", smooth=True)
    part(r, J, "stone")
    x, y = J["stone"]
    r.ellipse(x, y, 8.5, 10.5, "$silver", stroke="none")
    r.ellipse(x, y, 4.2, 6, "$dark", stroke="none")


def draw_simple(r, J, P):
    W = Walls(P)
    part(r, J, "body")
    r.poly(W.wrap(0.02, 0.5), "$wall")
    r.poly(W.face(0, 0.997, 0.04, 0.48), "$wall.shade", stroke="none")
    m = marble(P, 5)
    r.poly(m, "$marble")
    r.poly([m[1], m[2], m[3], m[4]], "$marble.shade", stroke="none")
    part(r, J, "kiswa")

    def cloth(v0):
        r.poly(W.wrap(v0, 1), "$kiswa")
        r.poly(W.face(0, 1, v0, 1), "$kiswa.shade", stroke="none")
        r.poly(W.wrap(*P["band"], 0.99), "$gold", stroke="none")
        mid = sum(P["band"]) / 2
        for u in (-0.72, -0.28, 0.14, 0.38, 0.62, 0.86):
            r.poly(W.diamond(u, mid, 0.06 if u > 0 else 0.12, 0.036), "$kiswa", stroke="none")

    cloth(0.07)
    r.draw("raised")
    r.poly(W.wrap(P["lift"] - P["strip"], P["lift"] + 0.02), "$strip")
    r.poly(W.face(0, 0.99, P["lift"] - P["strip"], P["lift"]), "$strip.shade", stroke="none")
    cloth(P["lift"])
    r.draw()
    part(r, J, "door")
    u0, u1, v0, v1 = P["door"]
    r.poly(W.face(u0, u1, v0, v1), "$gold", stroke="none")
    um = (u0 + u1) / 2
    for a, b in ((u0 + 0.04, um - 0.015), (um + 0.015, u1 - 0.04)):
        r.poly(W.face(a, b, v0 + 0.035, v1 - 0.04), "$gold.shade", stroke="none")
    part(r, J, "stone")
    x, y = J["stone"]
    for w, h, fill in ((7.5, 10, "$silver"), (3.8, 5.6, "$dark")):
        r.poly([(x - w * 0.5, y - h), (x + w * 0.5, y - h), (x + w, y - h * 0.5), (x + w, y + h * 0.5),
                (x + w * 0.5, y + h), (x - w * 0.5, y + h), (x - w, y + h * 0.5), (x - w, y - h * 0.5)], fill,
               stroke="none")


def draw_professional(r, J, P):
    W = Walls(P)
    part(r, J, "body")
    r.poly(W.wrap(0.02, 0.5), "$wall")
    r.poly(W.face(0, 0.997, 0.03, 0.48), "$wall.shade", stroke="none")
    m = marble(P, 4)
    r.poly(m, "$marble")
    r.poly([m[1], m[2], m[3], m[4]], "$marble.shade", stroke="none")
    part(r, J, "kiswa")
    b0, b1 = P["band"]

    def cloth(v0):
        r.poly(W.wrap(v0, 1), "$kiswa")
        r.poly(W.face(0, 0.995, v0 + 0.004, 0.995), "$kiswa.shade", stroke="none")
        # seams between the cloth's hanging lengths, below the band
        for u in (-0.67, -0.33):
            r.poly(W.face(u - 0.024, u + 0.024, v0 + 0.01, b0), "$kiswa.shade", stroke="none")
        for u in (0.56, 0.78):
            r.poly(W.face(u - 0.0115, u + 0.0115, v0 + 0.01, b0), "$kiswa", stroke="none")
        r.poly([W.at(-0.93, 0.965), W.at(-0.5, 0.968), W.at(-0.56, 0.945), W.at(-0.93, 0.94)], "$kiswa.light",
               stroke="none")
        r.poly(W.wrap(b0, b1, 0.995), "$gold", stroke="none")
        r.poly(W.face(0, 0.995, b0, b0 + 0.018), "$gold.shade", stroke="none")
        mid = (b0 + b1) / 2 + 0.004
        for u in (-0.8, -0.5, -0.2, 0.1, 0.26, 0.42, 0.58, 0.74, 0.9):
            r.poly(W.diamond(u, mid, 0.045 if u > 0 else 0.09, 0.024), "$kiswa", stroke="none")
        # small gold panels under the band
        for u in (-0.83, -0.5, -0.17):
            r.poly(W.diamond(u, b0 - 0.065, 0.085, 0.032), "$gold", stroke="none")
        for u in (0.67, 0.89):
            r.poly(W.diamond(u, b0 - 0.065, 0.055, 0.032), "$gold", stroke="none")

    cloth(0.055)
    r.draw("raised")
    r.poly(W.wrap(P["lift"] - P["strip"], P["lift"] + 0.01), "$strip")
    r.poly(W.face(0, 0.995, P["lift"] - P["strip"], P["lift"]), "$strip.shade", stroke="none")
    cloth(P["lift"])
    r.draw()
    part(r, J, "door")
    u0, u1, v0, v1 = P["door"]
    um = (u0 + u1) / 2
    # the embroidered curtain above the door, then the door
    r.poly(W.face(u0 - 0.035, u1 + 0.035, v0, 0.63), "$gold", stroke="none")
    r.poly(W.face(u0 - 0.012, u1 + 0.012, v0, 0.612), "$dark", stroke="none")
    r.poly(W.diamond(um, 0.53, 0.075, 0.055), "$gold", stroke="none")
    r.poly(W.face(u0, u1, v0, v1), "$gold", stroke="none")
    for a, b in ((u0 + 0.022, um - 0.01), (um + 0.01, u1 - 0.022)):
        r.poly(W.face(a, b, v0 + 0.02, v0 + 0.105), "$gold.shade", stroke="none")
        r.poly(W.face(a, b, v0 + 0.125, v1 - 0.025), "$gold.shade", stroke="none")
    part(r, J, "stone")
    x, y = J["stone"]
    r.ellipse(x, y, 5, 7, "$silver", stroke="none")
    r.ellipse(x + 0.2, y + 0.2, 2.6, 4, "$dark", stroke="none")


COLOURS = {
    "rounded": {"kiswa": "#383b45", "gold": "#ffd23f", "marble": "#f6f1e8", "wall": "#b8bcc4", "strip": "#ffffff",
                "silver": "#dfe5ec", "dark": "#1d1f25", "line": "#1f2127"},
    "simple": {"kiswa": "#383b45", "gold": "#ffd23f", "marble": "#f1ece2", "wall": "#b4b8bf", "strip": "#fbfaf6",
               "silver": "#dfe5ec", "dark": "#1d1f25", "line": "#30333b"},
    "professional": {"kiswa": "#343740", "gold": "#e2b843", "marble": "#ebe7de", "wall": "#a9acb1",
                     "strip": "#f8f6f0", "silver": "#c4cad1", "dark": "#1c1f26", "line": "#20232a"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "one soft toy cube, a fat gold band and a round-topped door",
        "simple": "crisp cut-card faces with a straight fold and a square door",
        "professional": "real ratios, cloth seams, a gold-framed curtain over the door and small gold panels"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Kaaba", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1), "d": 1290})
    r.view("side", {})
    r.state("draped", {"kiswa": {"swap": "plain"}})
    r.state("raised", {"kiswa": {"swap": "raised"}})
    r.data["description"] = (
        f"{style.capitalize()} Kaaba seen from its stone corner ({LOOK[style]}): a cube under black cloth with a gold "
        "band round the upper third, a golden door set above the ground on the right face, the silver-framed stone at "
        "the corner, a white marble base. States draped (rest) / raised (the cloth's lower part lifted over a white "
        "strip, grey stone walls showing, as in the pilgrimage season). Large scenery (stays put).")
    return r


if __name__ == "__main__":
    sys.exit(run("kaaba", build))
