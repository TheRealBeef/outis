#!/usr/bin/env python3
"""Egg in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the whole egg at rest; the lower shell with its cracked front rim when open)
  + inside (state-only, behind the body: the cracked opening seen from above, shell lining, albumen, yolk) + lid
  (std lid, state-only: the cracked-off top cap, its hinge on the crack's left end);
- ``PROPS``: proportions per style (width, height, egg bulge, crack height, opening depth, tooth size);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open) + brown variant.

    python scripts/dev/assets/items/egg.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/egg.py --style simple --save

Drawn three-quarter (a little from above: the opening shows as an ellipse); the side view is at eye level (a
flatter opening). Fold kind "lift": the cap tips up about the crack's left end and lifts (state rotate + y). The
rest drawing is the whole uncracked egg (the emoji's look) = state closed; open swaps the body to the lower
shell, shows the inside and the cap. Food: default motion pulse (no extra parts).
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, in_px  # noqa: E402

META = dict(id="egg", name="egg", emoji="1F95A", group="food_drink", subgroup="food-prepared",
            tags=["egg", "food", "breakfast", "shell", "chicken egg", "easter", "cooking"], kind="food",
            template="object_hinged", size_cm={"h": 5.7}, drawn="three_quarter", main="shell", tier=1)

SKELETON = {"body": (None, 0, "body"), "inside": ("body", -1, None), "hinge": ("body", 2, None),
            "lid": ("hinge", 2, "lid")}

PROPS = {
    "rounded": {"W": 124, "H": 150, "e": 0.12, "crack": 0.38, "oy": 0.3, "oys": 0.14, "tooth": 6.5, "n": 5,
                "tip": -34, "lift": 26, "slide": -6},
    "simple": {"W": 118, "H": 150, "e": 0.1, "crack": 0.38, "oy": 0.3, "oys": 0.14, "tooth": 4.0, "n": 7,
               "tip": -34, "lift": 26, "slide": -6},
    "professional": {"W": 114, "H": 150, "e": 0.1, "crack": 0.38, "oy": 0.28, "oys": 0.13, "tooth": 3.0, "n": 9,
                     "tip": -32, "lift": 26, "slide": -6},
}


def egg_at(P, a):
    """A point on the egg contour at angle a (degrees, 0 = right, 90 = bottom): wider below the middle."""
    t = math.radians(a)
    rx, ry = P["W"] / 2, P["H"] / 2
    return [round(rx * math.cos(t) * (1 + P["e"] * math.sin(t)), 2), round(-ry + ry * math.sin(t), 2)]


def smooth_egg(P, n=72):
    return [egg_at(P, 360 * j / n) for j in range(n)]


def faceted_egg(P, n=13):
    """Simple's cut-card egg: n flat facets, a flat bottom on the ground, a vertex at the top."""
    step = 360 / n
    pts = [egg_at(P, 90 + step / 2 + step * j) for j in range(n)]
    low = max(p[1] for p in pts)
    pts = [[p[0], round(p[1] - low, 2)] for p in pts]
    pts.sort(key=lambda p: math.atan2(p[1] + P["H"] / 2, p[0]) % (2 * math.pi))
    return pts


class Geo:
    """The crack shared by every style: split(outline) = lower / upper chains at the crack; rim_front / rim_back =
    the jagged opening's near (lower) and far halves."""

    def __init__(self, P, pts, side=False):
        self.P = P
        top = min(p[1] for p in pts)
        self.yc = round(top * (1 - P["crack"]), 2)
        self.pts = pts
        self.lower, self.upper, self.xr = self.split(pts, self.yc)
        self.ry = round(self.xr * (P["oys"] if side else P["oy"]), 2)

    @staticmethod
    def split(pts, yc):
        n = len(pts)
        cross = []
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if (a[1] - yc) * (b[1] - yc) < 0:
                t = (yc - a[1]) / (b[1] - a[1])
                cross.append((i, [round(a[0] + t * (b[0] - a[0]), 2), yc]))
        (i1, p1), (i2, p2) = cross
        ca = [p1] + [list(p) for p in pts[i1 + 1:i2 + 1]] + [p2]
        cb = [p2] + [list(p) for p in pts[i2 + 1:]] + [list(p) for p in pts[:i1 + 1]] + [p1]
        lower, upper = (ca, cb) if sum(p[1] for p in ca) / len(ca) > sum(p[1] for p in cb) / len(cb) else (cb, ca)
        if lower[0][0] < lower[-1][0]:
            lower = lower[::-1]
        if upper[0][0] > upper[-1][0]:
            upper = upper[::-1]
        return lower, upper, round(abs(p1[0]), 2)

    def rim(self, sgn, rx=None, ry=None, tooth=None):
        """Half the opening, left -> right: sgn 1 = the near (lower) half, -1 = the far half; teeth point away
        from the centre line (alternating), the ends sit on the crack's ends."""
        rx = self.xr if rx is None else rx
        ry = self.ry if ry is None else ry
        tooth = self.P["tooth"] if tooth is None else tooth
        m = self.P["n"] * 2
        out = []
        for j in range(m + 1):
            x = -rx + 2 * rx * j / m
            k = math.sqrt(max(0.0, 1 - (x / rx) ** 2))
            d = 0 if j in (0, m) else (tooth if j % 2 else -tooth * 0.4)
            out.append([round(x, 2), round(self.yc + sgn * (ry * k + d * k ** 0.5), 2)])
        return out

    def shell_open(self):
        """Lower shell: the contour below the crack (right -> left) and the near rim back (left -> right)."""
        return self.lower + self.rim(1)[1:-1]

    def cap(self):
        """The cap: the contour above the crack (left -> right) and the near rim's mirror (right -> left), so it
        covers the opening when shut."""
        return self.upper + self.rim(1)[::-1][1:-1]

    def opening(self):
        """The whole jagged opening: far half (left -> right) then the near half (right -> left)."""
        return self.rim(-1) + self.rim(1)[::-1][1:-1]


def crescent_on(pts, cy, a0, a1, depth, inset):
    """A shade crescent hugging the outline ``pts`` (points by angle round (0, cy)) from a0 to a1 degrees, ``inset``
    px inside the rim, ``depth`` px thick at its middle, tapering to nothing at both ends."""
    def at(a):
        best = min(pts, key=lambda p: abs((math.degrees(math.atan2(p[1] - cy, p[0])) - a + 180) % 360 - 180))
        return best

    rim, inner = [], []
    steps = 24
    for j in range(steps + 1):
        a = a0 + (a1 - a0) * j / steps
        t = math.radians(a)
        p = at(a)
        rr = math.hypot(p[0], p[1] - cy)
        k_out = (rr - inset) / rr
        k_in = (rr - inset - depth * math.sin(math.pi * j / steps)) / rr
        rim.append([round(rr * k_out * math.cos(t), 2), round(cy + rr * k_out * math.sin(t), 2)])
        inner.append([round(rr * k_in * math.cos(t), 2), round(cy + rr * k_in * math.sin(t), 2)])
    return rim + inner[::-1][1:-1]


def joints(G):
    return {"body": (0.0, 0.0), "inside": (0.0, G.yc), "hinge": (-G.xr, G.yc), "lid": (-G.xr, G.yc)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def sm(pts, step=3.0):
    return [list(q) for q in even(pts, step)]


def inside_shapes(r, G, style):
    """The opening's contents inside its jagged rim: the shell lining (far wall), albumen, yolk."""
    rx, ry, yc = G.xr, G.ry, G.yc
    t = G.P["tooth"]
    rim = G.opening()
    stroke = {} if style == "professional" else {"stroke": "none"}
    if style == "rounded":
        r.poly(sm(rim, 2.5), "$shell", smooth=True)
    else:
        r.poly(rim, "$shell")
    r.ellipse(0, yc + 1, rx - t - 2, ry - 1.5, "$shell.shade", stroke="none")
    ax, ay, ac = rx * 0.72, ry * 0.55, ry * 0.12
    if style == "simple":
        al = [[round(ax * math.cos(math.radians(a)), 2), round(yc + ac + ay * math.sin(math.radians(a)), 2)]
              for a in range(0, 360, 36)]
        r.poly(al, "$albumen", stroke="none")
        yo = [[round(-rx * 0.04 + rx * 0.34 * math.cos(math.radians(a)), 2),
               round(yc + ry * 0.02 + ry * 0.45 * math.sin(math.radians(a)), 2)] for a in range(0, 360, 45)]
        r.poly(yo, "$yolk", stroke="none")
    else:
        r.ellipse(0, yc + ac, ax, ay, "$albumen", **stroke)
        r.ellipse(-rx * 0.04, yc + ry * 0.02, rx * 0.34, ry * 0.47, "$yolk", **stroke)
        if style == "professional":
            r.ellipse(-rx * 0.14, yc - ry * 0.16, rx * 0.1, ry * 0.14, "$gloss", rotate=-15, stroke="none")


def draw_rounded(r, J, P):
    pts = smooth_egg(P)
    GG = {"": Geo(P, pts), "@side": Geo(P, pts, True)}
    cy = -P["H"] / 2
    part(r, J, "body")
    for sfx, name in (("", None), ("@side", "side")):
        if name:
            r.draw(name)
        r.poly(sm(pts), "$shell", smooth=True)
        r.poly(crescent_on(pts, cy, -12, 112, 15, 4), "$shell.shade", smooth=True, stroke="none")
    for sfx, G in GG.items():
        r.draw("open" + sfx)
        r.poly(sm(G.shell_open(), 2.5), "$shell", smooth=True)
        r.poly(crescent_on(pts, cy, -2, 112, 15, 4), "$shell.shade", smooth=True, stroke="none")
    r.draw()
    part(r, J, "inside")
    r.draw("side")
    for sfx, G in GG.items():
        r.draw("open" + sfx)
        inside_shapes(r, G, "rounded")
    r.draw()
    part(r, J, "hinge")
    part(r, J, "lid")
    r.draw("side")
    for sfx, G in GG.items():
        r.draw("cap" + sfx)
        r.poly(sm(G.cap(), 2.5), "$shell", smooth=True)
    r.draw()


def draw_simple(r, J, P):
    pts = [list(q) for q in fillet(faceted_egg(P), 2.5, 3)]
    GG = {"": Geo(P, pts), "@side": Geo(P, pts, True)}
    H = -min(p[1] for p in pts)
    a, b = (-P["W"] * 0.18, 4), (P["W"] * 0.6, -H * 0.66)

    def chord(poly):
        dark = chord_split(poly, a, b, least=6)[1]
        if dark:
            r.poly([list(p) for p in dark], "$shell.shade", stroke="none")

    part(r, J, "body")
    for name in (None, "side"):
        if name:
            r.draw(name)
        r.poly(pts, "$shell")
        chord(pts)
    for sfx, G in GG.items():
        r.draw("open" + sfx)
        r.poly(G.shell_open(), "$shell")
        chord(G.lower + [[-G.xr * 0.6, G.yc + G.ry * 0.8], [G.xr * 0.6, G.yc + G.ry * 0.8]])
    r.draw()
    part(r, J, "inside")
    r.draw("side")
    for sfx, G in GG.items():
        r.draw("open" + sfx)
        inside_shapes(r, G, "simple")
    r.draw()
    part(r, J, "hinge")
    part(r, J, "lid")
    r.draw("side")
    for sfx, G in GG.items():
        r.draw("cap" + sfx)
        r.poly(G.cap(), "$shell")
    r.draw()


def draw_professional(r, J, P):
    pts = smooth_egg(P, 96)
    GG = {"": Geo(P, pts), "@side": Geo(P, pts, True)}
    cy = -P["H"] / 2
    shade = crescent_on(pts, cy, -20, 125, 13, 1.5)
    gloss = crescent_on(pts, cy, 196, 246, 5, 9)
    part(r, J, "body")
    for name in (None, "side"):
        if name:
            r.draw(name)
        r.poly(sm(pts, 2.5), "$shell", smooth=True)
        r.poly(shade, "$shell.shade", smooth=True, stroke="none")
        r.poly(gloss, "$gloss", smooth=True, stroke="none")
    for sfx, G in GG.items():
        r.draw("open" + sfx)
        r.poly(sm(G.shell_open(), 2.0), "$shell", smooth=True)
        r.poly(crescent_on(pts, cy, -6, 125, 13, 1.5), "$shell.shade", smooth=True, stroke="none")
    r.draw()
    part(r, J, "inside")
    r.draw("side")
    for sfx, G in GG.items():
        r.draw("open" + sfx)
        inside_shapes(r, G, "professional")
    r.draw()
    part(r, J, "hinge")
    part(r, J, "lid")
    r.draw("side")
    for sfx, G in GG.items():
        r.draw("cap" + sfx)
        r.poly(sm(G.cap(), 2.0), "$shell", smooth=True)
        r.poly(gloss, "$gloss", smooth=True, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"shell": "#fff3dc", "albumen": "#ffffff", "yolk": "#ffb52e", "line": "#4a3826"},
    "simple": {"shell": "#fdf4e3", "albumen": "#ffffff", "yolk": "#ffc23a", "line": "#644f38"},
    "professional": {"shell": "#f3ece0", "albumen": "#fbfaf6", "yolk": "#e8a838", "gloss": "#ffffff",
                     "line": "#5a4c3e"},
}
BROWN = {
    "rounded": {"shell": "#e3a467", "line": "#4a2a10"},
    "simple": {"shell": "#d9a06a", "line": "#6b4423"},
    "professional": {"shell": "#c8956a", "line": "#4f3220"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the egg: the shared skeleton and metadata, that style's drawing, views, states, variant."""
    P = PROPS[style]
    pts = faceted_egg(P) if style == "simple" else smooth_egg(P)
    G = Geo(P, pts)
    J = joints(G)
    r = Rig("Egg", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "inside": {"swap": "side"}, "lid": {"swap": "side"}})
    shut = {"rotate": 0, "x": 0, "y": 0}
    up = {"rotate": P["tip"], "x": in_px(P["slide"]), "y": in_px(-P["lift"])}
    r.state("closed", {"body": {"swap": "plain"}, "inside": {"swap": "plain"}, "lid": {"swap": "plain"},
                       "hinge": shut})
    r.state("open", {"body": {"swap": "open"}, "inside": {"swap": "open"}, "lid": {"swap": "cap"}, "hinge": up})
    r.state("closed@side", {"body": {"swap": "side"}, "inside": {"swap": "side"}, "lid": {"swap": "side"},
                            "hinge": shut})
    r.state("open@side", {"body": {"swap": "open@side"}, "inside": {"swap": "open@side"},
                          "lid": {"swap": "cap@side"}, "hinge": up})
    r.variant("colour", "brown", colours=BROWN[style])
    r.data["description"] = (f"{style.capitalize()} whole white hen's egg standing on its broad end, three-quarter "
                             "view a little from above; side view; states closed (whole) and open (the top cap "
                             "cracks off and tips up, showing the shell lining, albumen and yolk); brown-shell "
                             "colour variant.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "egg"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"egg-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
