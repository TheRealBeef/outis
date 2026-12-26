#!/usr/bin/env python3
"""Game die in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the cube: front face, lit top, shaded right face) + pips (the dots on the three faces,
  one drawing per rolled number) (professional: a white gloss streak on the front's top left, in the body);
- ``PROPS``: proportions per style (edge length, top depth, corner radius, pip radius);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states one .. six (the front face shows that number) + the
  white colour variant.

    python scripts/dev/assets/items/game_die.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/game_die.py --style simple --save

Drawn "side": the front face to the viewer, the top recedes up-right, the right face shows (light from the top left:
top lit, right face in shade). Opposite faces add up to seven in every state. Default motion spin (a tumbling roll).
Rig coords: y down, ground at y 0, x 0 under the centre.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet  # noqa: E402

META = dict(id="game_die", name="game die", emoji="1F3B2", group="activities", subgroup="game",
            tags=["die", "dice", "game die", "game", "board game", "chance", "luck", "roll"], kind="object",
            template="object_rigid", drawn="side", main="die", tier=1, aliases=["die", "dice"])

SKELETON = {"body": (None, 0), "pips": ("body", 1)}

PROPS = {
    "rounded": {"S": 108, "dx": 38, "dy": 34, "rr": 16, "pr": 0.105, "n": 18},
    "simple": {"S": 110, "dx": 38, "dy": 32, "rr": 4, "pr": 0.1, "n": 8},
    "professional": {"S": 112, "dx": 36, "dy": 30, "rr": 3, "pr": 0.085, "n": 22},
}

FACES = {1: (3, 2), 2: (1, 3), 3: (1, 5), 4: (1, 2), 5: (1, 4), 6: (2, 3)}
NAMES = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
MAIN = 5

LAYOUT = {1: [(0.5, 0.5)], 2: [(0.27, 0.27), (0.73, 0.73)], 3: [(0.27, 0.27), (0.5, 0.5), (0.73, 0.73)],
          4: [(0.27, 0.27), (0.73, 0.27), (0.27, 0.73), (0.73, 0.73)],
          5: [(0.27, 0.27), (0.73, 0.27), (0.5, 0.5), (0.27, 0.73), (0.73, 0.73)],
          6: [(0.27, 0.24), (0.73, 0.24), (0.27, 0.5), (0.73, 0.5), (0.27, 0.76), (0.73, 0.76)]}


class Geo:
    """The oblique cube shared by every style: front(u, v), top(u, v), right(u, v) map a face's unit square (u
    left to right / front to back, v bottom to top / front to back) to rig px."""

    def __init__(self, P):
        self.P = P
        self.S, self.dx, self.dy = P["S"], P["dx"], P["dy"]
        self.x0 = -(self.S + self.dx) / 2

    def front(self, u, v):
        return (self.x0 + u * self.S, -v * self.S)

    def top(self, u, v):
        return (self.x0 + u * self.S + v * self.dx, -self.S - v * self.dy)

    def right(self, u, v):
        return (self.x0 + self.S + u * self.dx, -v * self.S - u * self.dy)

    def quad(self, face):
        f = getattr(self, face)
        return [f(0, 0), f(1, 0), f(1, 1), f(0, 1)]

    def hull(self):
        S, dx, dy, x0 = self.S, self.dx, self.dy, self.x0
        return [(x0, 0), (x0 + S, 0), (x0 + S + dx, -dy), (x0 + S + dx, -S - dy), (x0 + dx, -S - dy), (x0, -S)]

    def pip(self, face, uc, vc, rad, n):
        """A round pip on a face: a circle in the face's unit square, mapped (skewed / squashed on top and right)."""
        f = getattr(self, face)
        return [tuple(round(c, 2) for c in f(uc + rad * math.cos(2 * math.pi * i / n + 0.4),
                                              vc + rad * math.sin(2 * math.pi * i / n + 0.4))) for i in range(n)]


def joints(G):
    return {"body": (0.0, -G.S / 2), "pips": G.front(0.5, 0.5)}


def part(r, J, pid, **kw):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z, **kw)


def pips(r, G, P, value, fill, smooth):
    """Every face's pips for the front value (front, top, right)."""
    top, right = FACES[value]
    for face, n in (("front", value), ("top", top), ("right", right)):
        for uc, vc in LAYOUT[n]:
            r.poly(G.pip(face, uc, vc, P["pr"], P["n"]), fill, smooth=smooth, stroke="none")


def pip_states(r, G, P, fill, smooth):
    part(r, {"pips": G.front(0.5, 0.5)}, "pips")
    pips(r, G, P, MAIN, fill, smooth)
    for v in FACES:
        if v != MAIN:
            r.draw(NAMES[v])
            pips(r, G, P, v, fill, smooth)
    r.draw()


def draw_rounded(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    hull = fillet(G.hull(), P["rr"])
    r.poly(even(hull, 3), "$die", smooth=True)
    r.poly(clip(hull, G.quad("top")), "$top", stroke="none")
    r.poly(clip(hull, G.quad("right")), "$die.shade", stroke="none")
    pip_states(r, G, P, "$pip", True)


def draw_simple(r, J, P):
    G = Geo(P)
    S = G.S
    part(r, J, "body")
    hull = fillet(G.hull(), P["rr"])
    r.poly(hull, "$die")
    r.poly(clip(hull, G.quad("top")), "$top", stroke="none")
    front = clip(hull, G.quad("front"))
    _, dark = chord_split(front, G.front(0.42, -0.1), G.front(1.1, 0.5), least=6)
    if dark:
        r.poly(dark, "$die.shade", stroke="none")
    r.poly(clip(hull, G.quad("right")), "$die.shade", stroke="none")
    pip_states(r, G, P, "$pip", False)


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    hull = fillet(G.hull(), P["rr"])
    r.poly(hull, "$die")
    r.poly(clip(hull, G.quad("top")), "$die.light")
    r.poly(clip(hull, G.quad("right")), "$die.shade")
    (ax, ay), (bx, by) = G.front(0.1, 0.9), G.front(0.42, 0.9)
    lens = [(ax + (bx - ax) * t, ay - 3.2 * math.sin(math.pi * t) ** 0.7) for t in (i / 10 for i in range(11))]
    lens += [(ax + (bx - ax) * t, ay + 2.2 * math.sin(math.pi * t) ** 0.7) for t in (i / 10 for i in range(9, 0, -1))]
    r.poly([(round(x, 2), round(y, 2)) for x, y in lens], "#ffffff", smooth=True, stroke="none")
    pip_states(r, G, P, "$pip", False)


COLOURS = {
    "rounded": {"die": "#e8443a", "top": "#ff7a6e", "pip": "#ffffff", "line": "#5a1410"},
    "simple": {"die": "#e8443a", "top": "#ff7466", "pip": "#ffffff", "line": "#8c2923"},
    "professional": {"die": "#c94a3f", "pip": "#f8efdc", "line": "#501e19"},
}
WHITE = {
    "rounded": {"die": "#f4f1ea", "top": "#ffffff", "pip": "#4a4f5a", "line": "#3a3f48"},
    "simple": {"die": "#f2eee6", "top": "#ffffff", "pip": "#4a4f5a", "line": "#6b7078"},
    "professional": {"die": "#efebe2", "pip": "#3a3f48", "line": "#4a4e55"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "chunky soft toy block", "simple": "crisp cut-card cube with faceted pips",
        "professional": "clean plastic cube with a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Game die", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    w = round(1.6 * (G.S + G.dx) / G.S, 2)
    h = round(1.6 * (G.S + G.dy) / G.S, 2)
    r.asset(style=style, size_cm={"h": h, "w": w, "d": 1.6}, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for v, name in NAMES.items():
        r.state(name, {"pips": {"swap": "plain" if v == MAIN else name}})
    r.variant("colour", "white", colours=WHITE[style])
    r.wear("hand_r", "centre", fit="held", spot=J["body"])
    r.data["description"] = (f"{style.capitalize()} {LOOK[style]}: a red game die, front face, lit top and shaded "
                             "right face with white pips; states one .. six (the front shows that number, opposite "
                             "faces add to seven); colour variant white; spin rolls it. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "game_die"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"game_die-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
