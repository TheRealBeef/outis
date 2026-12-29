#!/usr/bin/env python3
"""Laptop in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + screen (std screen, joint on the three-quarter hinge line) + hinge_side /
  screen_side (the lid as the side view shows it, on the side-view hinge), the same in every style;
- ``PROPS``: proportions per style (deck width / depth, base thickness, screen height, tilt, corner radius);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (open = on, off, closed).

    python scripts/dev/assets/items/laptop.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/laptop.py --style simple --save

Drawn three-quarter: the front faces the viewer, turned a little right (the back edge recedes up-left, the left
side face shows). A view cannot move a joint, so the lid is two parts on two hinges: ``screen`` folds in the
three-quarter view (scale_y about the hinge, through edge-on to -1: lying on the deck, showing the cover) and has
no side drawing; ``hinge_side`` (a drawing-less pivot) turns about the side-view hinge and carries
``screen_side``, the lid drawn only in the side view.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="laptop", name="laptop", emoji="1F4BB", group="objects", subgroup="computer",
            tags=["laptop", "computer", "notebook", "work", "office", "screen"], kind="object",
            template="object_hinged", size_cm={"h": 22, "w": 32, "d": 22}, drawn="three_quarter", main="case",
            tier=1, aliases=["notebook computer", "computer"])

SKELETON = {"body": (None, 0), "screen": ("body", -1), "hinge_side": ("body", 2), "screen_side": ("hinge_side", 2),
            "lid": ("body", 2), "rim": ("body", -2)}

PROPS = {
    "rounded": {"W": 158, "k": 22, "dy": 38, "T": 13, "S": 84, "t": 9, "L": 7, "D": 124, "back": 14, "rr": 9, "ls": 11},
    "simple": {"W": 166, "k": 22, "dy": 36, "T": 10, "S": 88, "t": 10, "L": 5, "D": 128, "back": 14, "rr": 2.5, "ls": 8},
    "professional": {"W": 170, "k": 21, "dy": 35, "T": 8, "S": 90, "t": 11, "L": 4, "D": 130, "back": 14,
                     "rr": 2, "ls": 5.5},
}

KEYS_V = 0.66  # middle of the key field, front to back


class Geo:
    """The three-quarter projection shared by every style: deck(u, v) is a point on the deck top (u 0..1 left to
    right, v 0..1 front to back), scr(u, v) a point on the open screen face (v 0..1 hinge to top)."""

    def __init__(self, P):
        self.P = P
        W, k, dy, T = P["W"], P["k"], P["dy"], P["T"]
        self.fx0 = -W / 2 + k / 2
        self.HY = -T - dy
        self.side_hinge = (-P["D"] / 2, -T)
        self.b = dy / P["S"]
        e = P["rr"] + 1
        s = (W - 2 * e) / (W + k)
        x0 = self.fx0 - k
        cross = self.b / (1 + self.b)
        self.lid_pivot = (round(x0 + e / (1 - s), 2), self.HY)
        self.lid_sx_open = round(1 - (1 - s) / cross, 4)
        s2 = (W - 2 * e) / (W + P["t"])
        self.hinge = (round((x0 + e - s2 * (x0 - P["t"])) / (1 - s2), 2), self.HY)
        self.screen_sx_closed = round(1 - (1 - s2) / (1 - cross), 4)

    def deck(self, u, v, lift=0.0):
        P = self.P
        return [round(self.fx0 + u * P["W"] - v * P["k"], 2), round(-P["T"] - v * P["dy"] - lift, 2)]

    def ground(self, u, v):
        P = self.P
        return [round(self.fx0 + u * P["W"] - v * P["k"], 2), round(-v * P["dy"], 2)]

    def scr(self, u, v):
        P = self.P
        x0 = self.fx0 - P["k"]
        w = P["W"]
        return [round(x0 + u * w - v * P["t"], 2), round(self.HY - v * P["S"], 2)]

    def quad(self, fn, u0, u1, v0, v1, **kw):
        return [fn(u0, v0, **kw), fn(u1, v0, **kw), fn(u1, v1, **kw), fn(u0, v1, **kw)]

    def mirror(self, pts):
        """Points of the closed lid (as they lie on the deck), drawn mirrored about the hinge line and stretched by
        1 / b: the closed state's scale_y -b lays them back where they belong. b = deck depth / screen height, so
        the face flipped at -b (closed -> open, before the edge-on moment) fits under the deck, which hides it (the
        open lid sits behind the body)."""
        return [[x, round(self.HY - (y - self.HY) / self.b, 2)] for x, y in pts]

    def hull(self, lift=0.0):
        """The base's outer shape (front face + left face + top) as one hexagon: one outline round the slab."""
        top = lambda u, v: self.deck(u, v, lift)  # noqa: E731
        return [self.ground(0, 0), self.ground(1, 0), top(1, 0), top(1, 1), top(0, 1), self.ground(0, 1)]

    def lid_top(self, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        return self.quad(self.deck, u0, u1, v0, v1, lift=self.P["L"])


def slab(x, y, length, thick, ang):
    """A thin slab from (x, y) along angle ang (degrees from +x, counter-clockwise on screen), thick to its
    back (above it once it lies flat): the lid seen from the side."""
    a = math.radians(ang)
    dx, dy = math.cos(a), -math.sin(a)
    nx, ny = dy, -dx
    p0, p1 = [x, y], [x + dx * length, y + dy * length]
    return [[round(p0[0], 2), round(p0[1], 2)], [round(p1[0], 2), round(p1[1], 2)],
            [round(p1[0] + nx * thick, 2), round(p1[1] + ny * thick, 2)],
            [round(p0[0] + nx * thick, 2), round(p0[1] + ny * thick, 2)]]


def joints(G):
    return {"body": (0.0, 0.0), "screen": G.hinge, "hinge_side": G.side_hinge, "screen_side": G.side_hinge,
            "lid": G.lid_pivot, "rim": (0.0, G.HY)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "screen", "lid") else None, z=z)


def lid_and_rim(r, J, G, P, style):
    """``rim`` is the lid's edge (thickness L, round ends in rounded) behind the body and the open screen and under
    the closed lid, so the edge-on frames show a soft slab of the lid's thickness, not a hairline with sharp
    tips."""
    screen = next(p for p in r.data["parts"] if p["id"] == "screen")
    closed = screen["swaps"].pop("closed")["shapes"]
    screen["swaps"].pop("closed@side", None)
    screen["swaps"]["shut"] = screen["swaps"]["shut@side"] = {"shapes": []}
    part(r, J, "lid")
    r.draw("down")
    for sh in closed:
        r._shape(sh)
    empty_views(r, "open", "side", "open@side", "down@side")
    part(r, J, "rim")
    L, x0, x1 = P["L"], G.deck(0, 1)[0], G.deck(1, 1)[0]
    if style == "rounded":
        rad = L / 2
        r.capsule([x0 + P["rr"] + rad, G.HY - rad + 0.5], [x1 - P["rr"] - rad, G.HY - rad + 0.5], rad, fill="$case")
    else:
        i = P["rr"] + 1
        r.poly([[x0 + i, G.HY - L + 0.5], [x1 - i, G.HY - L + 0.5], [x1 - i, G.HY + 2], [x0 + i, G.HY + 2]], "$case")
    empty_views(r, "side")


def soft(pts, rad, n=4):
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
    """Extra points along long edges, about ``step`` apart: the renderer's Catmull-Rom smoothing overshoots into
    knobs where a short fillet segment meets a long straight edge; even spacing keeps the corners clean."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * k / n, 2), round(p[1] + (q[1] - p[1]) * k / n, 2)] for k in range(n)]
    return out


def poly(r, P, pts, fill, **kw):
    """A poly in the style's corners: rounded = filleted and smooth, else as given."""
    if P.get("soft"):
        rad = kw.pop("rad", P["rr"])
        return r.poly(even(soft(pts, rad, n=3), rad * 0.6), fill, smooth=True, **kw)
    return r.poly(pts, fill, **kw)


def side_body(r, G, P, front_face=True):
    """The base seen from the side (front to the right): a thin slab with rounded front corners."""
    D, T = P["D"], P["T"]
    r.draw("side")
    poly(r, P, [[-D / 2, -T], [D / 2, -T], [D / 2, 0], [-D / 2, 0]], "$case")
    if front_face:
        poly(r, P, [[-D / 2 + 2, -T * 0.45], [D / 2 - 2, -T * 0.45], [D / 2 - 3, -1], [-D / 2 + 3, -1]], "$case.shade",
             stroke="none")
    return r


def side_lid(r, G, P, display=None):
    """The lid in the side view: a slab from the side hinge, tilted back (top to the left)."""
    hx, hy = G.side_hinge
    ang = 90 + P["back"]
    L = P["D"]
    r.draw("side")
    ov = P["rr"] * 0.5 if P.get("soft") else 0.0
    a = math.radians(ang)
    poly(r, P, slab(hx + math.sin(a) * ov, hy + math.cos(a) * ov, L, P["ls"] + ov, ang), "$case")
    if display:
        r.poly(slab(hx, hy, L - 4, 1.4, ang), display, stroke="none")
    return r


def empty_views(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def _chord(fn):
    """Simple's hard shade on a face: the lower-right corner cut off by one straight chord."""
    return [fn(0.5, 0.09), fn(0.95, 0.09), fn(0.95, 0.62)]


def draw_simple(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly([G.deck(0, 0), G.deck(1, 0), G.ground(1, 0), G.ground(0, 0)], "$case.shade")
    r.poly([G.deck(0, 0), G.deck(0, 1), G.ground(0, 1), G.ground(0, 0)], "$case.shade")
    r.poly(G.quad(G.deck, 0, 1, 0, 1), "$case")
    r.poly([G.deck(0.62, 0), G.deck(1, 0), G.deck(1, 0.55)], "$case.shade", stroke="none")
    r.poly(G.quad(G.deck, 0.07, 0.93, 0.42, 0.9), "$keys", stroke="none")
    r.poly(G.quad(G.deck, 0.36, 0.64, 0.08, 0.34), "$case.shade", stroke="none")
    side_body(r, G, P).draw()
    part(r, J, "screen")
    for sw, disp in ((None, "$display"), ("off", "$dark")):
        r.draw(sw)
        r.poly(G.quad(G.scr, 0, 1, 0, 1), "$bezel")
        r.poly(G.quad(G.scr, 0.06, 0.94, 0.1, 0.91), disp, stroke="none")
        r.poly(_chord(G.scr), f"{disp}.shade", stroke="none")
    r.draw()
    r.draw("closed").poly(G.mirror([G.deck(0, 0, P["L"]), G.deck(1, 0, P["L"]), G.deck(1, 0), G.deck(0, 0)]),
                          "$case.shade")
    r.poly(G.mirror([G.deck(0, 0, P["L"]), G.deck(0, 1, P["L"]), G.deck(0, 1), G.deck(0, 0)]), "$case.shade")
    r.poly(G.mirror(G.lid_top()), "$case")
    r.poly(G.mirror([G.deck(0.62, 0.0, P["L"]), G.deck(1, 0.0, P["L"]), G.deck(1, 0.55, P["L"])]), "$case.shade",
           stroke="none")
    empty_views(r, "side", "off@side", "closed@side")
    part(r, J, "hinge_side")
    part(r, J, "screen_side")
    side_lid(r, G, P).draw()


def draw_rounded(r, J, P):
    """One soft hull per slab (base, closed lid) with the shade faces inside it, stroke none: one outline round each
    piece, no doubled rings where filleted faces overlap."""
    G = Geo(P)
    P = dict(P, soft=True)
    part(r, J, "body")
    poly(r, P, G.hull(), "$case")
    poly(r, P, [G.deck(0, 0), G.deck(1, 0), G.ground(1, 0), G.ground(0, 0)], "$case.shade", stroke="none",
         rad=2)
    poly(r, P, [G.deck(0, 0), G.deck(0, 1), G.ground(0, 1), G.ground(0, 0)], "$case.shade", stroke="none",
         rad=2)
    poly(r, P, G.quad(G.deck, 0.11, 0.89, 0.46, 0.86), "$keys", stroke="none")
    poly(r, P, G.quad(G.deck, 0.37, 0.63, 0.12, 0.34), "$case.shade", stroke="none")
    side_body(r, G, P).draw()
    part(r, J, "screen")
    poly(r, P, G.quad(G.scr, 0, 1, 0, 1), "$case")
    poly(r, P, G.quad(G.scr, 0.08, 0.92, 0.11, 0.89), "$display", stroke="none")
    r.draw("off")
    poly(r, P, G.quad(G.scr, 0, 1, 0, 1), "$case")
    poly(r, P, G.quad(G.scr, 0.08, 0.92, 0.11, 0.89), "$dark", stroke="none")
    r.draw("closed")
    L = P["L"]
    lid = G.mirror([G.deck(0, 0), G.deck(1, 0), G.deck(1, 0, L), G.deck(1, 1, L), G.deck(0, 1, L), G.deck(0, 1)])
    poly(r, P, lid, "$case")
    poly(r, P, G.mirror([G.deck(0, 0, P["L"]), G.deck(1, 0, P["L"]), G.deck(1, 0), G.deck(0, 0)]), "$case.shade",
         stroke="none", rad=2)
    poly(r, P, G.mirror([G.deck(0, 0, P["L"]), G.deck(0, 1, P["L"]), G.deck(0, 1), G.deck(0, 0)]), "$case.shade",
         stroke="none", rad=2)
    empty_views(r, "side", "off@side", "closed@side")
    part(r, J, "hinge_side")
    part(r, J, "screen_side")
    side_lid(r, G, P).draw()


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly([G.deck(0, 0), G.deck(1, 0), G.ground(1, 0), G.ground(0, 0)], "$case.shade")
    r.poly([G.deck(0, 0), G.deck(0, 1), G.ground(0, 1), G.ground(0, 0)], "$case.shade")
    r.poly(G.quad(G.deck, 0, 1, 0, 1), "$case")
    r.poly(G.quad(G.deck, 0.06, 0.94, 0.4, 0.92), "$keys")
    for i in range(4):
        v0 = 0.44 + i * 0.12
        r.poly(G.quad(G.deck, 0.09, 0.91, v0, v0 + 0.07), "$keys.light", stroke="none")
    r.poly(G.quad(G.deck, 0.36, 0.64, 0.08, 0.33), "$case.light")
    side_body(r, G, P).draw()
    part(r, J, "screen")
    r.poly(G.quad(G.scr, 0, 1, 0, 1), "$bezel")
    r.poly(G.quad(G.scr, 0.045, 0.955, 0.08, 0.93), "$display")
    r.poly([G.scr(0.6, 0.93), G.scr(0.76, 0.93), G.scr(0.5, 0.08), G.scr(0.34, 0.08)], "$display.light",
           stroke="none")
    r.draw("off").poly(G.quad(G.scr, 0, 1, 0, 1), "$bezel")
    r.poly(G.quad(G.scr, 0.045, 0.955, 0.08, 0.93), "$dark")
    r.poly([G.scr(0.6, 0.93), G.scr(0.76, 0.93), G.scr(0.5, 0.08), G.scr(0.34, 0.08)], "$dark.light",
           stroke="none")
    r.draw("closed").poly(G.mirror([G.deck(0, 0, P["L"]), G.deck(1, 0, P["L"]), G.deck(1, 0), G.deck(0, 0)]),
                          "$case.shade")
    r.poly(G.mirror([G.deck(0, 0, P["L"]), G.deck(0, 1, P["L"]), G.deck(0, 1), G.deck(0, 0)]), "$case.shade")
    r.poly(G.mirror(G.lid_top()), "$case")
    L = P["L"]
    r.poly(G.mirror([G.deck(0.07, 0.86, L), G.deck(0.17, 0.86, L), G.deck(0.33, 0.22, L), G.deck(0.23, 0.22, L)]),
           "$case.light", stroke="none")
    empty_views(r, "side", "off@side", "closed@side")
    part(r, J, "hinge_side")
    part(r, J, "screen_side")
    side_lid(r, G, P).draw()


COLOURS = {
    "rounded": {"case": "#b8c4d2", "keys": "#4a5566", "display": "#3d8bff", "dark": "#2e3d57", "line": "#33445f"},
    "simple": {"case": "#b8c4d2", "keys": "#4a4f5a", "display": "#8fc4ff", "dark": "#5d6b80", "line": "#2a4a6f",
               "bezel": "#7b889a"},
    "professional": {"case": "#c4cad1", "keys": "#4e5a61", "bezel": "#4f5b63", "display": "#6a9fd6",
                     "dark": "#546e7a", "line": "#455061"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the laptop: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Laptop", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    lid_and_rim(r, J, G, P, style)
    r.part("keys", G.deck(0.5, KEYS_V), parent="body", z=1)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "screen": {"swap": "side"}, "screen_side": {"swap": "side"},
                    "lid": {"swap": "side"}, "rim": {"swap": "side"}, "keys": {"joint_x": 0.0, "joint_y": -P["T"]}})
    close = 90 + P["back"]
    lid_up = {"swap": "open", "scale_y": 1, "scale_x": G.lid_sx_open}
    r.state("open", {"screen": {"swap": "plain", "scale_y": 1, "scale_x": 1}, "lid": lid_up})
    r.state("off", {"screen": {"swap": "off", "scale_y": 1, "scale_x": 1}, "lid": lid_up})
    r.state("closed", {"screen": {"swap": "shut", "scale_y": -round(G.b, 4), "scale_x": G.screen_sx_closed},
                       "lid": {"swap": "down", "scale_y": -round(G.b, 4), "scale_x": 1}})
    lid_side = {"swap": "side", "scale_y": 1, "scale_x": 1}
    r.state("open@side", {"screen": {"swap": "side", "scale_y": 1}, "lid": lid_side, "hinge_side": {"rotate": 0}})
    r.state("off@side", {"screen": {"swap": "side", "scale_y": 1}, "lid": lid_side, "hinge_side": {"rotate": 0}})
    r.state("closed@side", {"screen": {"swap": "side", "scale_y": 1}, "lid": lid_side,
                            "hinge_side": {"rotate": close}})
    r.data["description"] = (f"{style.capitalize()} silver laptop, three-quarter view from the "
                             "front; side view; states open (screen on), off, closed (the lid folds on its hinge).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c",
                                                  "laptop"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"laptop-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
