#!/usr/bin/env python3
"""Padlock in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the lock case with its keyhole) + shackle (std handle: the U loop, its joint
  on the long leg where it enters the case top), the same in every style;
- ``PROPS``: proportions per style (case width / height / depth, corner radius, shackle bar, arch height);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (locked, unlocked).

    python scripts/dev/assets/items/padlock.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/padlock.py --style simple --save

Drawn three-quarter: the front face to the viewer turned a little right (the depth recedes up-left, the left end
and the top show). Unlocked = the shackle pops up out of the case (state y): the short leg comes free of the top, the long one
stays in (a swing about the long leg was tried: scale_x through edge-on read as a thin hook, dropped).
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, in_px  # noqa: E402

META = dict(id="padlock", name="padlock", emoji="1F512", group="objects", subgroup="lock",
            tags=["padlock", "lock", "locked", "security", "secure", "private", "closed"], kind="object",
            template="object_hinged", size_cm={"h": 8}, drawn="three_quarter", main="brass", tier=1,
            aliases=["lock", "locked"])

SKELETON = {"body": (None, 0, "body"), "shackle": ("body", -1, "handle")}

PROPS = {
    "rounded": {"W": 104, "H": 84, "k": 16, "dy": 12, "D": 44, "rr": 18, "t": 15, "hh": 58, "uL": 0.25,
                "uR": 0.75, "lift": 40},
    "simple": {"W": 100, "H": 80, "k": 15, "dy": 11, "D": 40, "rr": 3, "t": 12, "hh": 60, "uL": 0.24,
               "uR": 0.76, "lift": 36},
    "professional": {"W": 96, "H": 78, "k": 13, "dy": 10, "D": 36, "rr": 4, "t": 9, "hh": 62, "uL": 0.23,
                     "uR": 0.77, "lift": 32},
}


class Geo:
    """The three-quarter case shared by every style: pt(u, h, v) = a point on the case (u 0..1 left to right,
    h 0..1 bottom to top, v 0..1 front to back)."""

    def __init__(self, P):
        self.P = P
        self.x0 = -P["W"] / 2 + P["k"] / 2

    def pt(self, u, h, v):
        P = self.P
        return [round(self.x0 + u * P["W"] - v * P["k"], 2), round(-h * P["H"] - v * P["dy"], 2)]

    def hull(self):
        """Front face + left end + top as one hexagon: one outline round the case."""
        p = self.pt
        return [p(0, 0, 0), p(1, 0, 0), p(1, 1, 0), p(1, 1, 1), p(0, 1, 1), p(0, 0, 1)]

    def face(self, u0, u1, h0, h1):
        p = self.pt
        return [p(u0, h0, 0), p(u1, h0, 0), p(u1, h1, 0), p(u0, h1, 0)]

    def end(self):
        p = self.pt
        return [p(0, 0, 0), p(0, 1, 0), p(0, 1, 1), p(0, 0, 1)]

    def top(self):
        p = self.pt
        return [p(0, 1, 0), p(1, 1, 0), p(1, 1, 1), p(0, 1, 1)]

    def legs(self):
        """(xL, xR, y): the shackle's leg centres where they enter the top (mid depth)."""
        P = self.P
        a, b = self.pt(P["uL"], 1, 0.5), self.pt(P["uR"], 1, 0.5)
        return a[0], b[0], a[1]


def joints(G):
    xL, _, y = G.legs()
    return {"body": (0.0, 0.0), "shackle": (xL, y)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def soft(pts, rad, n=3):
    """Rounded: each corner replaced by a short quadratic curve (fillet of about ``rad``)."""
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for j in range(n + 1):
            s = j / n
            out.append([round((1 - s) ** 2 * p0[0] + 2 * (1 - s) * s * p[0] + s * s * p1[0], 2),
                        round((1 - s) ** 2 * p0[1] + 2 * (1 - s) * s * p[1] + s * s * p1[1], 2)])
    return out


def even(pts, step):
    """Extra points along long edges about ``step`` apart (smoothing overshoots where short fillet segments meet
    long straight edges)."""
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * j / n, 2), round(p[1] + (q[1] - p[1]) * j / n, 2)] for j in range(n)]
    return out


def spoly(r, pts, fill, rad, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 3)), fill, smooth=True, **kw)


def loop(xL, xR, y, hh, t, downL, downR, n=14):
    """The shackle: a U of bar width t over leg centres xL / xR, outer top hh above y; the long (left) leg runs
    downL below y, the short (right) one downR. Arch = half ellipse (n segments: few = faceted)."""
    cx = (xL + xR) / 2
    a = (xR - xL) / 2 + t / 2
    ai = a - t
    ry = min(a, hh - 4)
    ys = y - hh + ry
    out = [[xL - t / 2, y + downL]]
    for j in range(n + 1):
        ang = math.pi + math.pi * j / n
        out.append([round(cx + a * math.cos(ang), 2), round(ys + ry * math.sin(ang), 2)])
    out += [[xR + t / 2, y + downR], [xR - t / 2, y + downR]]
    ryi = ry - t
    for j in range(n + 1):
        ang = -math.pi * j / n
        out.append([round(cx + ai * math.cos(ang), 2), round(ys + ryi * math.sin(ang), 2)])
    out.append([xL + t / 2, y + downL])
    return out, (cx, ys, a, ry)


def keyhole(cx, cy, s):
    """A keyhole: (circle centre / radius, the slot below as a trapezoid)."""
    return (cx, cy, s), [[cx - s * 0.42, cy + s * 0.3], [cx + s * 0.42, cy + s * 0.3], [cx + s * 0.75, cy + s * 2.3],
                         [cx - s * 0.75, cy + s * 2.3]]


def side_case(P):
    D, H = P["D"], P["H"] + P["dy"] / 2
    return [[-D / 2, -H], [D / 2, -H], [D / 2, 0], [-D / 2, 0]], H


def legs_down(P, G):
    """How far each leg reaches into the case (locked): the long one deep, the short one just past the top."""
    return P["lift"] + 10, P["dy"] / 2 + 4


def draw_rounded(r, J, P):
    G = Geo(P)
    rr = P["rr"]
    part(r, J, "body")
    spoly(r, G.hull(), "$brass", rr)
    p = G.pt
    spoly(r, [p(0.02, 0.1, 0.06), p(0.02, 0.88, 0.06), p(0.02, 0.88, 0.8), p(0.02, 0.12, 0.8)], "$brass.shade", 4,
          stroke="none")
    cx, cy = G.pt(0.5, 0.58, 0)
    (kx, ky, ks), slot = keyhole(cx, cy, 8)
    r.circle(kx, ky, ks, "$hole", stroke="none")
    spoly(r, slot, "$hole", 2, stroke="none")
    D_pts, H = side_case(P)
    r.draw("side")
    spoly(r, D_pts, "$brass", rr * 0.7)
    r.poly([[P["D"] / 2 - 12, -H + 12], [P["D"] / 2 - 7, -H + 14], [P["D"] / 2 - 7, -12], [P["D"] / 2 - 12, -10]],
           "$brass.shade", stroke="none", smooth=True)
    r.draw()
    part(r, J, "shackle")
    xL, xR, y = G.legs()
    dL, dR = legs_down(P, G)
    pts, _ = loop(xL, xR, y, P["hh"], P["t"], dL, dR)
    r.poly(pts, "$steel", smooth=True)
    r.draw("side")
    t = P["t"]
    r.capsule([0, y + dL], [0, y - P["hh"] + t / 2], t / 2, fill="$steel")
    r.draw()


def draw_simple(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly(G.hull(), "$brass")
    r.poly(G.end(), "$brass.shade", stroke="none")
    face = G.face(0, 1, 0, 1)
    _, dark = chord_split(face, G.pt(0.3, 0, 0), G.pt(1, 0.68, 0), least=6)
    if dark:
        r.poly([list(p) for p in dark], "$brass.shade", stroke="none")
    cx, cy = G.pt(0.5, 0.6, 0)
    s = 8
    oct_ = [[round(cx + s * math.cos(math.pi / 8 + j * math.pi / 4), 2),
             round(cy + s * math.sin(math.pi / 8 + j * math.pi / 4), 2)] for j in range(8)]
    r.poly(oct_, "$hole", stroke="none")
    _, slot = keyhole(cx, cy, s)
    r.poly(slot, "$hole", stroke="none")
    D_pts, H = side_case(P)
    r.draw("side").poly(D_pts, "$brass")
    D = P["D"]
    r.poly([[D / 2 - 10, -H], [D / 2, -H], [D / 2, 0], [D / 2 - 10, 0]], "$brass.shade", stroke="none")
    r.draw()
    part(r, J, "shackle")
    xL, xR, y = G.legs()
    dL, dR = legs_down(P, G)
    pts, (acx, ys, a, ry) = loop(xL, xR, y, P["hh"], P["t"], dL, dR, n=5)
    r.poly(pts, "$steel")
    t = P["t"]
    r.poly([[xR, ys], [xR + t / 2 - 2, ys + 2], [xR + t / 2 - 2, y + dR - 1], [xR, y + dR - 1]], "$steel.shade",
           stroke="none")
    r.draw("side")
    r.poly([[-t / 2, y + dL], [-t / 2, y - P["hh"] + 4], [-t / 2 + 4, y - P["hh"]], [t / 2 - 4, y - P["hh"]],
            [t / 2, y - P["hh"] + 4], [t / 2, y + dL]], "$steel")
    r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    part(r, J, "body")
    r.poly(G.hull(), "$brass")
    r.poly(G.end(), "$brass.shade")
    r.poly(G.top(), "$brass.light")
    r.poly(G.face(0, 1, 0, 0.12), "$brass.shade", stroke="none")
    a, b = G.pt(0.07, 0.5, 0), G.pt(0.14, 0.5, 0)
    c, d = G.pt(0.2, 0.9, 0), G.pt(0.13, 0.9, 0)
    r.poly([a, b, c, d], "$brass.light", stroke="none")
    cx, cy = G.pt(0.5, 0.6, 0)
    r.ellipse(cx, cy + 6, 13, 18, "$plate")
    (kx, ky, ks), slot = keyhole(cx, cy, 5.5)
    r.circle(kx, ky, ks, "$hole", stroke="none")
    r.poly(slot, "$hole", stroke="none")
    D_pts, H = side_case(P)
    r.draw("side").poly(D_pts, "$brass")
    D = P["D"]
    r.poly([[-D / 2, -H * 0.12], [D / 2, -H * 0.12], [D / 2, 0], [-D / 2, 0]], "$brass.shade", stroke="none")
    r.poly([[-D / 2 + 5, -H * 0.5], [-D / 2 + 9, -H * 0.5], [-D / 2 + 9, -H * 0.88], [-D / 2 + 5, -H * 0.88]],
           "$brass.light", stroke="none")
    r.draw()
    part(r, J, "shackle")
    xL, xR, y = G.legs()
    dL, dR = legs_down(P, G)
    t = P["t"]
    pts, (acx, ys, a, ry) = loop(xL, xR, y, P["hh"], t, dL, dR, n=16)
    r.poly(pts, "$steel")
    r.poly(crescent(acx, ys, a - 1.4, ry - 1.4, 300, 360, t * 0.38), "$steel.shade", smooth=True,
           stroke="none")
    r.poly([[xR + t / 2 - 1.4 - t * 0.38, ys], [xR + t / 2 - 1.4, ys], [xR + t / 2 - 1.4, y + dR - 1],
            [xR + t / 2 - 1.4 - t * 0.38, y + dR - 1]], "$steel.shade", stroke="none")
    r.poly([[xL - t / 2 + 2, ys + 10], [xL - t / 2 + 4.6, ys + 10], [xL - t / 2 + 4.6, ys - 10],
            [xL - t / 2 + 2.4, ys - 8]], "$steel.light", stroke="none")
    r.draw("side")
    r.poly([[-t / 2, y + dL], [-t / 2, y - P["hh"] + 4], [-t / 2 + 3, y - P["hh"]], [t / 2 - 3, y - P["hh"]],
            [t / 2, y - P["hh"] + 4], [t / 2, y + dL]], "$steel")
    r.poly([[t / 2 - 3, y - P["hh"] + 6], [t / 2 - 1, y - P["hh"] + 6], [t / 2 - 1, y + dL], [t / 2 - 3, y + dL]],
           "$steel.shade", stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"brass": "#f0b040", "steel": "#b8c4d2", "hole": "#4a3510", "line": "#5a3a10"},
    "simple": {"brass": "#ffd23f", "steel": "#b8c4d2", "hole": "#5d4a1a", "line": "#8a5a0e"},
    "professional": {"brass": "#e2b843", "steel": "#c4cad1", "hole": "#3a2e14", "plate": "#c99a2e",
                     "line": "#5a4410"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the padlock: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Padlock", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "shackle": {"swap": "side"}})
    r.state("locked", {"shackle": {"swap": "plain", "y": 0}})
    r.state("unlocked", {"shackle": {"swap": "plain", "y": in_px(-P["lift"])}})
    r.state("locked@side", {"shackle": {"swap": "side", "y": 0}})
    r.state("unlocked@side", {"shackle": {"swap": "side", "y": in_px(-P["lift"])}})
    r.data["description"] = (f"{style.capitalize()} brass padlock with a silver shackle, three-quarter view from the "
                             "front; side view; states locked and unlocked (the shackle pops up, its short leg "
                             "free of the case).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "padlock"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"padlock-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
